"""Documents in construction: create, list, read, update (API_SPECIFICATION.md §8.4; P1).

Every read goes through `AccessPolicy.filter_query` (INV-4): an unreadable document is `404`,
like an absent one. `update` locks the row, checks `If-Match` (API-03) and journals the names of
the fields changed, never their content (INV-6). A sealed document only accepts a change of
`internal_visibility` (DB-23); the slug is frozen by the database once a page is archived (DOM-01).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError, NotFoundError
from kimoko.core.etag import check_if_match, etag_of
from kimoko.core.idempotency import CommitHook
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.domain.continuation import cycle_error, would_close_a_cycle
from kimoko.modules.documents.domain.documents import (
    INSTITUTIONAL_ROLES,
    bulk_archive_allowed,
    slug_candidates,
    slugify,
    validate_fields,
    validate_slug,
)
from kimoko.modules.documents.repositories import documents
from kimoko.modules.documents.repositories.documents import (
    DocumentRecord,
    DocumentRef,
    PageCounts,
)
from kimoko.modules.documents.services.common import load_target, member
from kimoko.modules.identity.api import organization_settings

__all__ = ["DocumentDetail", "DocumentPage", "DocumentService", "DocumentView"]

_ENDPOINT = "GET /documents"
SORTS = ("updated", "created", "title")


@dataclass(frozen=True, slots=True)
class DocumentView:
    record: DocumentRecord
    etag: str


@dataclass(frozen=True, slots=True)
class DocumentDetail:
    record: DocumentRecord
    etag: str
    pages: PageCounts
    can: dict[str, bool]
    continues: DocumentRef | None = None  # E8.4: null when the predecessor is not readable
    followed_by: tuple[DocumentRef, ...] = ()


@dataclass(frozen=True, slots=True)
class DocumentPage:
    items: list[DocumentRecord]
    next_cursor: str | None


class DocumentService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec) -> None:
        self._sessions = sessions
        self._cursors = cursors
        self._audit = AuditLog()

    # --- P1: create ------------------------------------------------------------------------

    async def create(
        self,
        policy: AccessPolicy,
        *,
        title: str,
        slug: str | None = None,
        description: str | None = None,
        is_institutional: bool = False,
        internal_visibility: str = "org",
        language: str = "fr",
        category: str | None = None,
        doc_type: str | None = None,
        continues_document_id: UUID | None = None,
        on_commit: CommitHook[DocumentView] | None = None,
    ) -> DocumentView:
        policy.require(Permission.DOCUMENT_CREATE)
        organization_id, user_id = member(policy)
        title = title.strip()
        validate_fields(
            title=title,
            description=description,
            category=category,
            doc_type=doc_type,
            language=language,
            internal_visibility=internal_visibility,
        )
        if is_institutional and not (policy.context.roles & INSTITUTIONAL_ROLES):
            raise KimokoError(ErrorCode.FORBIDDEN_ACTION)  # an institutional holding (DOM-04)
        candidates = [validate_slug(slug)] if slug is not None else slug_candidates(slugify(title))
        for candidate in candidates:
            try:
                async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
                    if continues_document_id is not None:
                        await self._require_readable(uow, policy, continues_document_id)
                    document_id = ids.new_id()
                    await documents.insert(
                        uow.session,
                        document_id=document_id,
                        organization_id=organization_id,
                        slug=candidate,
                        title=title,
                        description=description,
                        author_id=user_id,
                        is_institutional=is_institutional,
                        internal_visibility=internal_visibility,
                        language=language,
                        category=category,
                        doc_type=doc_type,
                        continues_document_id=continues_document_id,
                    )
                    await self._audit.append(
                        uow,
                        AuditActor.of(policy.context),
                        AuditOperation.DOCUMENT_CREATED,
                        "document",
                        document_id,
                        {"origin": "direct", "institutional": is_institutional},
                    )
                    record = await documents.read(uow.session, policy, document_id, organization_id)
                    assert record is not None  # the author reads their own document
                    view = _view(record)
                    if on_commit is not None:
                        await on_commit(uow, view)
                return view
            except KimokoError as error:
                if error.code is not ErrorCode.SLUG_TAKEN:
                    raise
        raise KimokoError(ErrorCode.SLUG_TAKEN)  # explicit, or twenty candidates all taken

    # --- Lists and reads -------------------------------------------------------------------

    async def list(
        self,
        policy: AccessPolicy,
        *,
        mine: bool,
        state: str | None,
        q: str | None,
        sort: str,
        limit: int,
        cursor: str | None,
    ) -> DocumentPage:
        organization_id, user_id = member(policy)
        if sort not in SORTS or state not in (None, "in_construction", "archived", "sealed"):
            raise _invalid("sort" if sort not in SORTS else "state")
        scope = query_scope(
            _ENDPOINT, org=str(organization_id), user=str(user_id), mine=mine,
            state=state, q=q, sort=sort,
        )  # fmt: skip
        after = None if cursor is None else _after(self._cursors.decode(cursor, scope=scope), sort)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            rows = await documents.read_many(
                uow.session,
                policy,
                organization_id,
                author_id=user_id if mine else None,
                state=state,
                title_contains=q,
                sort=sort,
                after=after,
                limit=limit + 1,
            )
        items, more = rows[:limit], len(rows) > limit
        next_cursor = None
        if more:
            last = items[-1]
            marker = last.title if sort == "title" else _key(last, sort).isoformat()
            next_cursor = self._cursors.encode(CursorPosition(scope, (marker, str(last.id))))
        return DocumentPage(items, next_cursor)

    async def get(self, policy: AccessPolicy, document_id: UUID) -> DocumentDetail:
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record = await documents.read(uow.session, policy, document_id, organization_id)
            if record is None:
                raise NotFoundError()
            return await self._detail(uow, policy, record)

    # --- Update ----------------------------------------------------------------------------

    async def update(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        if_match: str | None,
        changes: dict[str, Any],
    ) -> DocumentDetail:
        organization_id, _ = member(policy)
        validate_fields(
            title=changes.get("title"),
            description=changes.get("description"),
            category=changes.get("category"),
            doc_type=changes.get("doc_type"),
            language=changes.get("language"),
            internal_visibility=changes.get("internal_visibility"),
        )
        if "slug" in changes:
            validate_slug(changes["slug"])
        if "title" in changes:
            changes["title"] = changes["title"].strip()
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record = await documents.read(
                uow.session, policy, document_id, organization_id, lock=True
            )
            if record is None:
                raise NotFoundError()
            target = await load_target(uow, record)
            policy.require(Permission.DOCUMENT_UPDATE, target)
            check_if_match(if_match, etag_of(record.id, record.updated_at))
            if record.state == "sealed" and set(changes) - {"internal_visibility"}:
                raise KimokoError(ErrorCode.DOCUMENT_SEALED)  # DB-23
            if changes.get("continues_document_id") is not None:
                await self._require_readable(uow, policy, changes["continues_document_id"])
                # DOM-02: no loop. The lock orders concurrent writers; the trigger repeats the
                # check for any writer that does not come through here (ADR 0053).
                await documents.lock_continuations(uow.session, organization_id)
                chain = await documents.continuation_chain(
                    uow.session, organization_id, changes["continues_document_id"]
                )
                if would_close_a_cycle(document_id, chain):
                    raise cycle_error()
            changes = {k: v for k, v in changes.items() if getattr(record, k) != v}
            if changes:
                await documents.update(uow.session, organization_id, document_id, changes)
                await self._audit.append(
                    uow,
                    AuditActor.of(policy.context),
                    AuditOperation.DOCUMENT_UPDATED,
                    "document",
                    document_id,
                    {"fields": sorted(changes)},
                )
                record = await documents.read(uow.session, policy, document_id, organization_id)
                assert record is not None
            return await self._detail(uow, policy, record)

    # --- Internals -------------------------------------------------------------------------

    async def _detail(
        self, uow: UnitOfWork, policy: AccessPolicy, record: DocumentRecord
    ) -> DocumentDetail:
        target = await load_target(uow, record)
        counts = await documents.page_counts(uow.session, policy.context, record.id)
        organization_id, _ = member(policy)
        settings = await organization_settings(uow, organization_id)
        can = {
            "update": policy.can(Permission.DOCUMENT_UPDATE, target),
            "invite": policy.can(Permission.DOCUMENT_INVITE, target),
            # R9, DOM-06: a document with an archived page, not sealed yet (drafts are told on
            # the attempt: the person may not see them all).
            "seal": record.state == "archived" and policy.can(Permission.DOCUMENT_SEAL, target),
            # The grouped archiving. H-08: never a guest. INV-10: nor anyone once sealed.
            "archive_pages": record.state != "sealed"
            and policy.can(Permission.PAGE_ARCHIVE, target)
            and bulk_archive_allowed(settings),
        }
        continues = (
            None
            if record.continues_document_id is None
            else await documents.read_ref(
                uow.session, policy, record.continues_document_id, organization_id
            )
        )
        followed_by = await documents.followers(uow.session, policy, record.id, organization_id)
        return DocumentDetail(
            record,
            etag_of(record.id, record.updated_at),
            counts,
            can,
            continues,
            tuple(followed_by),
        )

    async def _require_readable(
        self, uow: UnitOfWork, policy: AccessPolicy, document_id: UUID
    ) -> None:
        """A continuation targets a document the author may read, else it does not exist (INV-4)."""
        organization_id, _ = member(policy)
        if await documents.read(uow.session, policy, document_id, organization_id) is None:
            raise _invalid("continues_document_id")


def _view(record: DocumentRecord) -> DocumentView:
    return DocumentView(record, etag_of(record.id, record.updated_at))


def _invalid(field: str) -> KimokoError:
    return KimokoError(
        ErrorCode.VALIDATION_ERROR, field_errors=[FieldError(field, "INVALID", "invalid")]
    )


def _key(record: DocumentRecord, sort: str) -> datetime:
    return record.updated_at if sort == "updated" else record.created_at


def _after(position: CursorPosition, sort: str) -> tuple[Any, UUID]:
    try:
        marker, row_id = position.after
        if not isinstance(marker, str) or not isinstance(row_id, str):
            raise ValueError
        return (marker if sort == "title" else datetime.fromisoformat(marker)), UUID(row_id)
    except ValueError:
        raise KimokoError(ErrorCode.INVALID_CURSOR) from None
