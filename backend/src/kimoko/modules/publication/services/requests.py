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
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError, NotFoundError
from kimoko.core.events import Outbox
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.api import (
    PublishableDocument,
    ScopeCatalog,
    read_publishable_document,
    read_scope_catalog,
)
from kimoko.modules.publication.domain.options import RequestOptions, validate_options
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
    PublicationRequestCancelled,
    PublicationRequestSubmitted,
)
from kimoko.modules.publication.repositories import requests
from kimoko.modules.publication.repositories.requests import RequestRecord

__all__ = ["PublicationRequestService", "RequestView"]


@dataclass(frozen=True, slots=True)
class RequestView:
    request: RequestRecord
    scope: tuple[ScopeItem, ...]  # what was asked
    resolution: ScopeResolution | None  # what it covers today; None when it no longer resolves
    scope_error: ErrorCode | None  # why (a page withdrawn since, ...)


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


def _resolve(items: Sequence[ScopeItem], catalog: ScopeCatalog) -> ScopeResolution:
    return resolve_scope(
        items,
        [ScopePage(page.id, page.state) for page in catalog.pages],
        [ScopeBlock(b.id, b.page_id, b.sensitivity, b.unsourced) for b in catalog.blocks],
    )


class PublicationRequestService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._audit = AuditLog()

    async def create(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        scope: Sequence[ScopeItem],
        options: RequestOptions,
    ) -> RequestView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            document = await self._own_document(uow, policy, document_id, lock=True)
            checked = validate_options(options, now=clock.now())
            catalog = await read_scope_catalog(uow, document.organization_id, document.id)
            _check_items(scope, catalog)
            resolution = _resolve(scope, catalog)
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
        return RequestView(record, tuple(scope), resolution, None)

    async def update(
        self,
        policy: AccessPolicy,
        request_id: UUID,
        *,
        scope: Sequence[ScopeItem] | None = None,
        options: RequestOptions | None = None,
    ) -> RequestView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, document = await self._locked(uow, policy, request_id)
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
            resolution = _resolve(items, catalog)
            now = clock.now()
            checked = validate_options(options or record.options, now=now)
            await requests.update_options(
                uow.session, record.organization_id, record.id, checked, at=now
            )
            if scope is not None:
                await requests.replace_scope(
                    uow.session, record.organization_id, record.id, document.id, items
                )
            updated = await self._read(uow, record.organization_id, record.id)
        return RequestView(updated, items, resolution, None)

    async def submit(self, policy: AccessPolicy, request_id: UUID) -> RequestView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, document = await self._locked(uow, policy, request_id)
            require_transition(record.state, RequestState.AWAITING_AUTHORIZATION)
            items = tuple(await requests.list_scope(uow.session, record.organization_id, record.id))
            catalog = await read_scope_catalog(uow, document.organization_id, document.id)
            resolution = _resolve(items, catalog)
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
        return RequestView(updated, items, resolution, None)

    async def cancel(self, policy: AccessPolicy, request_id: UUID) -> RequestView:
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
        return RequestView(updated, items, None, None)

    async def get(self, policy: AccessPolicy, request_id: UUID) -> RequestView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            organization_id = self._organization(policy)
            record = await requests.read(uow.session, organization_id, request_id)
            if record is None:
                raise NotFoundError()
            document = await self._own_document(uow, policy, record.document_id)
            items = tuple(await requests.list_scope(uow.session, organization_id, record.id))
            catalog = await read_scope_catalog(uow, organization_id, document.id)
            try:
                resolution, error = _resolve(items, catalog), None
            except KimokoError as refused:  # a page withdrawn since: the read still answers
                resolution, error = None, refused.code
        return RequestView(record, items, resolution, error)

    # --- Internals -----------------------------------------------------------------------

    @staticmethod
    def _organization(policy: AccessPolicy) -> UUID:
        organization_id = policy.context.organization_id
        if organization_id is None:
            raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
        return organization_id

    async def _own_document(
        self, uow: UnitOfWork, policy: AccessPolicy, document_id: UUID, *, lock: bool = False
    ) -> PublishableDocument:
        """The document (`404` if the caller cannot read it) and the right to ask (`404` too)."""
        document = await read_publishable_document(uow, policy, document_id, lock=lock)
        policy.require(Permission.PUBLICATION_REQUEST, document.target)
        return document

    async def _locked(
        self, uow: UnitOfWork, policy: AccessPolicy, request_id: UUID
    ) -> tuple[RequestRecord, PublishableDocument]:
        """The request under lock, and its document: the request is read to find the document,
        then the document is locked first (the order every page write takes), then the request."""
        organization_id = self._organization(policy)
        found = await requests.read(uow.session, organization_id, request_id)
        if found is None:
            raise NotFoundError()
        document = await self._own_document(uow, policy, found.document_id, lock=True)
        record = await requests.read(uow.session, organization_id, request_id, lock=True)
        if record is None:
            raise NotFoundError()
        return record, document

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
