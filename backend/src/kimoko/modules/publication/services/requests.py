"""Publication requests, before authorisation (E10.2a, P5; R14, DOM-07, API-14; INV-3, INV-12).

One transaction per call. The document is read with the rights of the caller and locked, then
`publication.request` is required: the author of the document only, and anything else is a `404`
(see `policies`). A request is then read under its own lock.

- `create`: a `draft` request, its scope (resolved at once, so a scope that names a draft, a sacred
  block or a stranger is refused when it is written, not when it is sent) and its options.
- `update`: replaces the scope and the options, while the request is `draft`. After that the scope
  is the one the author sent: `PUBLICATION_INVALID_TRANSITION`, and the database refuses it too.
- `submit`: `draft → awaiting_authorization`. The scope is resolved again against the archived
  pages of that moment (a page withdrawn since is `SCOPE_NOT_ARCHIVED`); a scope that covers no page
  is refused. The authorisation itself is E10.3.
- `cancel`: `draft` or `awaiting_authorization → cancelled`.
- `get`: the request with its resolution, recomputed (the stored scope stays what was asked).

Each of `create`, `submit` and `cancel` journals (identifiers and counts only) and, for the last
two, writes its event to the outbox, in the same transaction.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError, NotFoundError
from kimoko.core.etag import check_if_match, etag_of
from kimoko.core.events import Outbox
from kimoko.core.idempotency import CommitHook
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.api import (
    PublishableDocument,
    ScopeCatalog,
    read_publishable_document,
    read_scope_catalog,
)
from kimoko.modules.publication.domain.checking import ENGINE_VERSION
from kimoko.modules.publication.domain.checks import Severity
from kimoko.modules.publication.domain.declaration import require_declaration
from kimoko.modules.publication.domain.options import RequestOptions, validate_options
from kimoko.modules.publication.domain.override import (
    OverrideTarget,
    decide_override,
    require_reason,
)
from kimoko.modules.publication.domain.request_state import RequestState, require_transition
from kimoko.modules.publication.domain.scope import (
    ScopeBlock,
    ScopeItem,
    ScopeItemType,
    ScopePage,
    ScopeResolution,
    resolve_scope,
)
from kimoko.modules.publication.events import (
    PublicationAuthorized,
    PublicationReady,
    PublicationRecheckRequested,
    PublicationRequestCancelled,
    PublicationRequestSubmitted,
)
from kimoko.modules.publication.repositories import checks, requests
from kimoko.modules.publication.repositories.checks import LastRun
from kimoko.modules.publication.repositories.policies import read_active_policies
from kimoko.modules.publication.repositories.requests import RequestRecord
from kimoko.modules.publication.services.future_page_decisions import (
    FuturePageView,
    PageRecheckStarted,
    future_page_views,
    open_page_recheck,
    override_page_result,
)

__all__ = [
    "AuthorizationStarted",
    "OverrideDone",
    "PublicationRequestService",
    "RequestPage",
    "RequestView",
    "resolve_items",
]


@dataclass(frozen=True, slots=True)
class RequestView:
    request: RequestRecord
    scope: tuple[ScopeItem, ...]  # what was asked
    resolution: ScopeResolution | None  # what it covers today; None when it no longer resolves
    scope_error: ErrorCode | None  # why (a page withdrawn since, ...)
    catalog: ScopeCatalog | None  # the document as it is: page numbers, blocks (None if unread)
    last_run: LastRun | None = None  # the latest campaign of checks (E10.3b), on a read
    ready: bool = False  # that campaign lets the publication through (INV-11)
    can_authorize: bool = False  # the caller may authorise or recheck (API-04)
    future_pages: tuple[FuturePageView, ...] = ()  # the campaigns of its future pages (E11.7c)

    @property
    def etag(self) -> str:
        return etag_of(self.request.id, self.request.updated_at)


@dataclass(frozen=True, slots=True)
class RequestPage:
    items: list[RequestRecord]
    next_cursor: str | None


def _scope_error(field_code: str) -> KimokoError:
    return KimokoError(
        ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("scope", field_code, field_code)]
    )


def _check_items(items: Sequence[ScopeItem], catalog: ScopeCatalog) -> None:
    """Exactly one `document` item, and every page and block named belongs to the document."""
    if sum(1 for item in items if item.item_type is ScopeItemType.DOCUMENT) != 1:
        raise _scope_error("DOCUMENT_ITEM_REQUIRED")
    page_ids = {page.id for page in catalog.pages}
    block_ids = {block.id for block in catalog.blocks}
    for item in items:
        if item.item_type is ScopeItemType.DOCUMENT and (item.page_id or item.block_id):
            raise _scope_error("INVALID")
        if item.item_type is ScopeItemType.PAGE and (
            item.page_id not in page_ids or item.block_id is not None
        ):
            raise _scope_error("UNKNOWN_PAGE")
        if item.item_type is ScopeItemType.BLOCK and (
            item.block_id not in block_ids or item.page_id is not None
        ):
            raise _scope_error("UNKNOWN_BLOCK")


def resolve_items(items: Sequence[ScopeItem], catalog: ScopeCatalog) -> ScopeResolution:
    return resolve_scope(
        items,
        [ScopePage(page.id, page.state) for page in catalog.pages],
        [ScopeBlock(b.id, b.page_id, b.sensitivity, b.unsourced) for b in catalog.blocks],
    )


@dataclass(frozen=True, slots=True)
class AuthorizationStarted:
    """`authorize` and `recheck`: the request is `checking`, its campaign is open."""

    request: RequestRecord
    run_id: UUID


@dataclass(frozen=True, slots=True)
class OverrideDone:
    """`override`: the result is lifted; the request is `ready` when the campaign now is. For a
    result of a future page (E11.7c), `page_id` and `page_ready`: the request does not move."""

    result_id: UUID
    overridden_by: UUID
    overridden_at: datetime
    reason: str
    request: RequestRecord
    page_id: UUID | None = None
    page_ready: bool = False


# The role an authoriser acts in, among those the user holds: the author of the document first.
_AUTHORIZING_ROLES = ("author", "archivist", "org_admin")


class PublicationRequestService:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec | None = None
    ) -> None:
        self._sessions = sessions
        self._cursors = cursors
        self._audit = AuditLog()

    async def create(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        scope: Sequence[ScopeItem],
        options: RequestOptions,
        on_commit: CommitHook[RequestView] | None = None,
    ) -> RequestView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            document = await self._own_document(uow, policy, document_id, lock=True)
            checked = validate_options(options, now=clock.now())
            catalog = await read_scope_catalog(uow, document.organization_id, document.id)
            _check_items(scope, catalog)
            resolution = resolve_items(scope, catalog)
            user_id = policy.context.user_id
            assert user_id is not None  # `publication.request` is a member's right
            request_id = ids.new_id()
            await requests.insert(
                uow.session,
                request_id=request_id,
                organization_id=document.organization_id,
                document_id=document.id,
                requested_by=user_id,
                at=clock.now(),
                options=checked,
            )
            await requests.replace_scope(
                uow.session, document.organization_id, request_id, document.id, scope
            )
            await self._journal(
                uow,
                policy,
                AuditOperation.PUBLICATION_REQUESTED,
                request_id,
                {"document_id": str(document.id), "scope_items": len(scope)},
            )
            record = await self._read(uow, document.organization_id, request_id)
            view = RequestView(
                record,
                tuple(scope),
                resolution,
                None,
                catalog,
                can_authorize=policy.can(Permission.PUBLICATION_AUTHORIZE, document.target),
            )
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def update(
        self,
        policy: AccessPolicy,
        request_id: UUID,
        *,
        if_match: str | None = None,
        scope: Sequence[ScopeItem] | None = None,
        options: RequestOptions | None = None,
        changes: dict[str, Any] | None = None,
        on_commit: CommitHook[RequestView] | None = None,
    ) -> RequestView:
        """`options` replaces the options; `changes` merges the named fields into the stored
        ones (the `PATCH`). With `if_match`, the version is checked under the lock (`428`/`412`)."""
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, document = await self._locked(uow, policy, request_id)
            if if_match is not None:
                check_if_match(if_match, etag_of(record.id, record.updated_at))
            if record.state is not RequestState.DRAFT:
                # The scope and the options are frozen from the submission on (R14).
                require_transition(record.state, RequestState.DRAFT)
            catalog = await read_scope_catalog(uow, document.organization_id, document.id)
            items = (
                tuple(scope)
                if scope is not None
                else tuple(
                    await requests.list_scope(uow.session, record.organization_id, record.id)
                )
            )
            if scope is not None:
                _check_items(items, catalog)
            resolution = resolve_items(items, catalog)
            now = clock.now()
            merged = options or replace(record.options, **(changes or {}))
            checked = validate_options(merged, now=now)
            await requests.update_options(
                uow.session, record.organization_id, record.id, checked, at=now
            )
            if scope is not None:
                await requests.replace_scope(
                    uow.session, record.organization_id, record.id, document.id, items
                )
            updated = await self._read(uow, record.organization_id, record.id)
            view = RequestView(
                updated,
                items,
                resolution,
                None,
                catalog,
                can_authorize=policy.can(Permission.PUBLICATION_AUTHORIZE, document.target),
            )
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def submit(
        self,
        policy: AccessPolicy,
        request_id: UUID,
        *,
        on_commit: CommitHook[RequestView] | None = None,
    ) -> RequestView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, document = await self._locked(uow, policy, request_id)
            require_transition(record.state, RequestState.AWAITING_AUTHORIZATION)
            items = tuple(await requests.list_scope(uow.session, record.organization_id, record.id))
            catalog = await read_scope_catalog(uow, document.organization_id, document.id)
            resolution = resolve_items(items, catalog)
            if not resolution.page_ids:
                raise _scope_error("EMPTY")
            await requests.set_state(
                uow.session,
                record.organization_id,
                record.id,
                RequestState.AWAITING_AUTHORIZATION,
                at=clock.now(),
            )
            await self._journal(
                uow,
                policy,
                AuditOperation.PUBLICATION_SUBMITTED,
                record.id,
                {
                    "document_id": str(document.id),
                    "pages": len(resolution.page_ids),
                    "blocks": len(resolution.block_ids),
                },
            )
            await Outbox().add(
                uow,
                AuditActor.of(policy.context),
                PublicationRequestSubmitted(request_id=record.id, document_id=document.id),
            )
            updated = await self._read(uow, record.organization_id, record.id)
            view = RequestView(
                updated,
                items,
                resolution,
                None,
                catalog,
                can_authorize=policy.can(Permission.PUBLICATION_AUTHORIZE, document.target),
            )
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def cancel(
        self,
        policy: AccessPolicy,
        request_id: UUID,
        *,
        on_commit: CommitHook[RequestView] | None = None,
    ) -> RequestView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, document = await self._locked(uow, policy, request_id)
            require_transition(record.state, RequestState.CANCELLED)
            await requests.set_state(
                uow.session,
                record.organization_id,
                record.id,
                RequestState.CANCELLED,
                at=clock.now(),
            )
            await self._journal(
                uow,
                policy,
                AuditOperation.PUBLICATION_CANCELLED,
                record.id,
                {"document_id": str(document.id), "from_state": record.state.value},
            )
            await Outbox().add(
                uow,
                AuditActor.of(policy.context),
                PublicationRequestCancelled(request_id=record.id, document_id=document.id),
            )
            updated = await self._read(uow, record.organization_id, record.id)
            items = tuple(await requests.list_scope(uow.session, record.organization_id, record.id))
            view = RequestView(
                updated,
                items,
                None,
                None,
                None,
                can_authorize=policy.can(Permission.PUBLICATION_AUTHORIZE, document.target),
            )
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def get(self, policy: AccessPolicy, request_id: UUID) -> RequestView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            organization_id = self._organization(policy)
            record = await requests.read(uow.session, organization_id, request_id)
            if record is None:
                raise NotFoundError()
            document = await read_publishable_document(uow, policy, record.document_id)
            try:  # who asks reads it; so does who may authorise it (an archivist, an administrator)
                policy.require(Permission.PUBLICATION_REQUEST, document.target)
            except NotFoundError:
                policy.require(Permission.PUBLICATION_AUTHORIZE, document.target)
            items = tuple(await requests.list_scope(uow.session, organization_id, record.id))
            catalog = await read_scope_catalog(uow, organization_id, document.id)
            try:
                resolution, error = resolve_items(items, catalog), None
            except KimokoError as refused:  # a page withdrawn since: the read still answers
                resolution, error = None, refused.code
            last = await checks.read_last_run(uow.session, organization_id, record.id)
            ready = False
            if last is not None:
                active = await read_active_policies(uow.session, organization_id)
                ready = last.ready({p.code for p in active if p.severity is Severity.BLOCKING})
            can_authorize = policy.can(Permission.PUBLICATION_AUTHORIZE, document.target)
            future = await future_page_views(uow, record, catalog)
        return RequestView(
            record, items, resolution, error, catalog, last, ready, can_authorize, future
        )

    async def authorize(
        self,
        policy: AccessPolicy,
        request_id: UUID,
        *,
        declaration_version: str,
        accepted: bool,
        on_commit: CommitHook[AuthorizationStarted] | None = None,
    ) -> AuthorizationStarted:
        """`awaiting_authorization → authorized → checking` in one transaction (R14, DOM-07): the
        declaration is kept with who accepted it and in which role, the run of checks is opened,
        and `PublicationAuthorized` starts it (the handler fills the run)."""
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, document = await self._locked(
                uow, policy, request_id, permission=Permission.PUBLICATION_AUTHORIZE
            )
            require_transition(record.state, RequestState.AUTHORIZED)
            require_declaration(declaration_version, accepted)
            if record.options.license is None:  # R14: the licence is the right to broadcast
                raise KimokoError(
                    ErrorCode.RIGHTS_REQUIRED,
                    field_errors=[FieldError("license", "RIGHTS_REQUIRED", "required")],
                )
            user_id = policy.context.user_id
            assert user_id is not None  # `publication.authorize` is a member's right
            role = self._role(policy, document)
            now = clock.now()
            await requests.insert_authorization(
                uow.session,
                organization_id=record.organization_id,
                request_id=record.id,
                authorized_by=user_id,
                authorized_role=role,
                at=now,
                declaration_version=declaration_version,
            )
            await requests.set_state(
                uow.session, record.organization_id, record.id, RequestState.AUTHORIZED, at=now
            )
            run_id = await self._open_run(uow, record)
            await requests.set_state(
                uow.session, record.organization_id, record.id, RequestState.CHECKING, at=now
            )
            await self._journal(
                uow,
                policy,
                AuditOperation.PUBLICATION_AUTHORIZED,
                record.id,
                {
                    "document_id": str(document.id),
                    "declaration_version": declaration_version,
                    "role": role,
                    "run_id": str(run_id),
                },
            )
            await Outbox().add(
                uow,
                AuditActor.of(policy.context),
                PublicationAuthorized(request_id=record.id, document_id=document.id, run_id=run_id),
            )
            started = AuthorizationStarted(
                await self._read(uow, record.organization_id, record.id), run_id
            )
            if on_commit is not None:
                await on_commit(uow, started)
        return started

    async def recheck(
        self,
        policy: AccessPolicy,
        request_id: UUID,
        *,
        on_commit: CommitHook[AuthorizationStarted] | None = None,
    ) -> AuthorizationStarted:
        """`needs_correction → checking`: a new campaign after the author corrected (DOM-07)."""
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, document = await self._locked(
                uow, policy, request_id, permission=Permission.PUBLICATION_AUTHORIZE
            )
            require_transition(record.state, RequestState.CHECKING)
            if record.state is not RequestState.NEEDS_CORRECTION:  # not `authorized`: use authorize
                raise KimokoError(ErrorCode.PUBLICATION_INVALID_TRANSITION)
            run_id = await self._open_run(uow, record)
            await requests.set_state(
                uow.session,
                record.organization_id,
                record.id,
                RequestState.CHECKING,
                at=clock.now(),
            )
            await Outbox().add(
                uow,
                AuditActor.of(policy.context),
                PublicationRecheckRequested(
                    request_id=record.id, document_id=document.id, run_id=run_id
                ),
            )
            started = AuthorizationStarted(
                await self._read(uow, record.organization_id, record.id), run_id
            )
            if on_commit is not None:
                await on_commit(uow, started)
        return started

    async def override(
        self,
        policy: AccessPolicy,
        result_id: UUID,
        reason: str,
        *,
        on_commit: CommitHook[OverrideDone] | None = None,
    ) -> OverrideDone:
        """A person lifts an `uncertain` result of the latest finished campaign (E10.4a; INV-11).

        If the campaign then lets the publication through, the request goes
        `needs_correction → checking → ready` in the same transaction (DOM-07); otherwise it stays
        in `needs_correction`. The journal keeps identifiers and the length of the reason, never
        its text (DB-17)."""
        text = require_reason(reason)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            organization_id = self._organization(policy)
            located = await checks.read_result(uow.session, organization_id, result_id)
            if located is None:
                raise NotFoundError()
            request_id, page_id, found = located
            record, _ = await self._locked(
                uow, policy, request_id, permission=Permission.PUBLICATION_AUTHORIZE
            )
            if page_id is not None:  # a future page (E11.7c, ADR 0081): the request stays
                lifted = await override_page_result(
                    uow, policy, record, page_id, result_id, found, text
                )
                done = OverrideDone(
                    result_id,
                    lifted.user_id,
                    lifted.at,
                    text,
                    await self._read(uow, organization_id, request_id),
                    page_id,
                    lifted.page_ready,
                )
                if on_commit is not None:
                    await on_commit(uow, done)
                return done
            last = await checks.read_last_run(uow.session, organization_id, request_id)
            in_latest = (
                last is not None
                and last.finished_at is not None
                and any(r.id == result_id for r in last.results)
            )
            decide_override(
                OverrideTarget(found.outcome, found.severity, found.lifted, in_latest),
                record.state,
            )
            user_id = policy.context.user_id
            assert user_id is not None  # `publication.authorize` is a member's right
            now = clock.now()
            if not await checks.lift_result(
                uow.session, organization_id, result_id, by=user_id, at=now, reason=text
            ):  # lifted meanwhile; the lock on the request makes this a safety net
                raise KimokoError(
                    ErrorCode.CHECK_NOT_OVERRIDABLE, extensions={"reason": "already_lifted"}
                )
            after = await checks.read_last_run(uow.session, organization_id, request_id)
            assert after is not None  # it was there before the lifting
            active = await read_active_policies(uow.session, organization_id)
            blocking = {p.code for p in active if p.severity is Severity.BLOCKING}
            to_state = RequestState.NEEDS_CORRECTION
            if after.ready(blocking):
                source = RequestState.NEEDS_CORRECTION
                for step in (RequestState.CHECKING, RequestState.READY):
                    require_transition(source, step)
                    await requests.set_state(uow.session, organization_id, request_id, step, at=now)
                    source = step
                to_state = RequestState.READY
                await Outbox().add(  # the publisher takes over (E11.3b, ADR 0072)
                    uow,
                    AuditActor.of(policy.context),
                    PublicationReady(
                        request_id=request_id, document_id=record.document_id, run_id=after.id
                    ),
                )
            await self._journal(
                uow,
                policy,
                AuditOperation.PUBLICATION_CHECK_OVERRIDDEN,
                request_id,
                {
                    "result_id": str(result_id),
                    "run_id": str(after.id),
                    "policy_code": found.policy_code,
                    "reason_length": len(text),
                    "from_state": record.state.value,
                    "to_state": to_state.value,
                },
            )
            done = OverrideDone(
                result_id, user_id, now, text, await self._read(uow, organization_id, request_id)
            )
            if on_commit is not None:
                await on_commit(uow, done)
        return done

    async def recheck_page(
        self,
        policy: AccessPolicy,
        request_id: UUID,
        page_id: UUID,
        *,
        on_commit: CommitHook[PageRecheckStarted] | None = None,
    ) -> PageRecheckStarted:
        """A new campaign of a blocked future page (E11.7c, ADR 0081): rights of `authorize`."""
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, _ = await self._locked(
                uow, policy, request_id, permission=Permission.PUBLICATION_AUTHORIZE
            )
            started = await open_page_recheck(uow, policy, record, page_id)
            if on_commit is not None:
                await on_commit(uow, started)
        return started

    async def list(
        self,
        policy: AccessPolicy,
        *,
        document_id: UUID | None,
        state: RequestState | None,
        limit: int,
        cursor: str | None,
    ) -> RequestPage:
        """The requests on the caller's own documents, newest first (INV-4: the author is the
        `WHERE`; a document that is not theirs gives an empty list, not a refusal)."""
        assert self._cursors is not None  # the router builds the service with its codec
        organization_id = self._organization(policy)
        user_id = policy.context.user_id
        if user_id is None:
            raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
        scope = query_scope(
            "publication-requests",
            org=str(organization_id),
            user=str(user_id),
            document=None if document_id is None else str(document_id),
            state=None if state is None else state.value,
        )
        after = None
        if cursor is not None:
            try:
                marker, row_id = self._cursors.decode(cursor, scope=scope).after
                after = (datetime.fromisoformat(str(marker)), UUID(str(row_id)))
            except ValueError:
                raise KimokoError(ErrorCode.INVALID_CURSOR) from None
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            rows = await requests.read_many(
                uow.session,
                organization_id,
                user_id,
                document_id=document_id,
                state=state,
                after=after,
                limit=limit + 1,
            )
        items, more = rows[:limit], len(rows) > limit
        next_cursor = None
        if more:
            last = items[-1]
            position = CursorPosition(scope, (last.requested_at.isoformat(), str(last.id)))
            next_cursor = self._cursors.encode(position)
        return RequestPage(items, next_cursor)

    # --- Internals -----------------------------------------------------------------------

    @staticmethod
    def _organization(policy: AccessPolicy) -> UUID:
        organization_id = policy.context.organization_id
        if organization_id is None:
            raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
        return organization_id

    async def _own_document(
        self,
        uow: UnitOfWork,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        lock: bool = False,
        permission: Permission = Permission.PUBLICATION_REQUEST,
    ) -> PublishableDocument:
        """The document (`404` if the caller cannot read it) and the right to ask, or to
        authorise (`404` too)."""
        document = await read_publishable_document(uow, policy, document_id, lock=lock)
        policy.require(permission, document.target)
        return document

    async def _locked(
        self,
        uow: UnitOfWork,
        policy: AccessPolicy,
        request_id: UUID,
        *,
        permission: Permission = Permission.PUBLICATION_REQUEST,
    ) -> tuple[RequestRecord, PublishableDocument]:
        """The request under lock, and its document: the request is read to find the document,
        then the document is locked first (the order every page write takes), then the request."""
        organization_id = self._organization(policy)
        found = await requests.read(uow.session, organization_id, request_id)
        if found is None:
            raise NotFoundError()
        document = await self._own_document(
            uow, policy, found.document_id, lock=True, permission=permission
        )
        record = await requests.read(uow.session, organization_id, request_id, lock=True)
        if record is None:
            raise NotFoundError()
        return record, document

    @staticmethod
    async def _open_run(uow: UnitOfWork, record: RequestRecord) -> UUID:
        return await checks.insert_run(
            uow.session,
            organization_id=record.organization_id,
            request_id=record.id,
            page_id=None,
            at=clock.now(),
            engine_version=ENGINE_VERSION,
        )

    @staticmethod
    def _role(policy: AccessPolicy, document: PublishableDocument) -> str:
        """The role the authoriser acts in: author of the document, else archivist or administrator
        (`authorized_role` references `role`)."""
        held = policy.context.roles
        if document.target.author_id == policy.context.user_id and "author" in held:
            return "author"
        return next((role for role in _AUTHORIZING_ROLES if role in held), "author")

    async def _read(
        self, uow: UnitOfWork, organization_id: UUID, request_id: UUID
    ) -> RequestRecord:
        record = await requests.read(uow.session, organization_id, request_id)
        assert record is not None  # written in this transaction
        return record

    async def _journal(
        self,
        uow: UnitOfWork,
        policy: AccessPolicy,
        operation: AuditOperation,
        request_id: UUID,
        details: dict[str, str | int],
    ) -> None:
        await self._audit.append(
            uow,
            AuditActor.of(policy.context),
            operation,
            "publication_request",
            request_id,
            details,
        )
