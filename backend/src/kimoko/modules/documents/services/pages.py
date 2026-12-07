"""Pages in construction (API_SPECIFICATION.md §8.3; P2, H-07, R1, R7).

Order of the checks: the document and the page are read with the rights in the query (`404`), then
`page.draft.write` (`403`), then `If-Match` (API-03), then the state (`PAGE_SEALED`). Writes lock
the document first, then the page. Each is journalled in the same transaction with identifiers and
field names only (INV-6).
"""

from __future__ import annotations

import builtins
from collections.abc import Sequence
from dataclasses import dataclass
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
from kimoko.modules.documents.domain.pages import (
    UNDATED,
    PageDate,
    moved_positions,
    validate_date,
    validate_labels,
)
from kimoko.modules.documents.policies import DocumentTarget
from kimoko.modules.documents.repositories import documents, pages
from kimoko.modules.documents.repositories.documents import DocumentRecord
from kimoko.modules.documents.repositories.pages import PageRecord
from kimoko.modules.documents.services.common import load_target, member

__all__ = ["PageListing", "PageService", "PageView"]

_ENDPOINT = "GET /documents/{id}/pages"
_STATES = (None, "draft", "archived", "withdrawn")


@dataclass(frozen=True, slots=True)
class PageView:
    record: PageRecord
    etag: str
    can: dict[str, bool]


@dataclass(frozen=True, slots=True)
class PageListing:
    items: list[PageRecord]
    next_cursor: str | None


class PageService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec) -> None:
        self._sessions = sessions
        self._cursors = cursors
        self._audit = AuditLog()

    async def list(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        state: str | None,
        limit: int,
        cursor: str | None,
    ) -> PageListing:
        organization_id, user_id = member(policy)
        if state not in _STATES:
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR,
                field_errors=[FieldError("state", "INVALID", "invalid")],
            )
        scope = query_scope(
            _ENDPOINT, org=str(organization_id), user=str(user_id), document=str(document_id),
            state=state,
        )  # fmt: skip
        after = None if cursor is None else _after(self._cursors.decode(cursor, scope=scope))
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            await self._document(uow, policy, document_id)
            rows = await pages.read_many(
                uow.session,
                policy,
                organization_id,
                document_id,
                state=state,
                after=after,
                limit=limit + 1,
            )
        items, next_cursor = rows[:limit], None
        if len(rows) > limit:
            last = items[-1]
            position = (
                ("1", str(last.draft_position))
                if last.state == "draft"
                else ("0", str(last.number))
            )
            next_cursor = self._cursors.encode(CursorPosition(scope, position))
        return PageListing(items, next_cursor)

    async def get(self, policy: AccessPolicy, page_id: UUID) -> PageView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record = await self._page(uow, policy, page_id)
            document = await self._document(uow, policy, record.document_id)
            return _view(policy, record, await load_target(uow, document))

    async def create(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        title: str = "",
        section_label: str | None = None,
        page_date: PageDate | None = None,
        author_label: str | None = None,
        unsourced_accepted: bool = False,
        on_commit: CommitHook[PageView] | None = None,
    ) -> PageView:
        organization_id, user_id = member(policy)
        validate_labels(title=title, section_label=section_label, author_label=author_label)
        page_date = (
            UNDATED
            if page_date is None
            else validate_date(page_date.start, page_date.end, page_date.precision)
        )
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            document = await self._document(uow, policy, document_id, lock=True)
            target = await load_target(uow, document)
            policy.require(Permission.PAGE_DRAFT_WRITE, target)
            if document.state == "sealed":
                raise KimokoError(ErrorCode.DOCUMENT_SEALED)  # INV-10
            page_id = ids.new_id()
            await pages.insert(
                uow.session,
                page_id=page_id,
                organization_id=organization_id,
                document_id=document_id,
                created_by=user_id,
                title=title,
                section_label=section_label,
                page_date=page_date,
                author_label=author_label,
                unsourced_accepted=unsourced_accepted,
            )
            await self._journal(
                uow, policy, AuditOperation.PAGE_CREATED, "page", page_id,
                {"document_id": str(document_id)},
            )  # fmt: skip
            view = _view(policy, await self._page(uow, policy, page_id), target)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def update(
        self,
        policy: AccessPolicy,
        page_id: UUID,
        *,
        if_match: str | None,
        changes: dict[str, Any],
    ) -> PageView:
        """`changes`: the fields sent, among `title`, `section_label`, `author_label`,
        `unsourced_accepted` and `date` (a `PageDate`, or `None` for undated)."""
        organization_id, _ = member(policy)
        columns = _columns(changes)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, target = await self._draft_for_write(uow, policy, page_id, if_match)
            columns = {k: v for k, v in columns.items() if getattr(record, k) != v}
            if columns:
                await pages.update(uow.session, organization_id, page_id, columns)
                await self._journal(
                    uow, policy, AuditOperation.PAGE_DRAFT_UPDATED, "page", page_id,
                    {"document_id": str(record.document_id), "fields": sorted(columns)},
                )  # fmt: skip
                record = await self._page(uow, policy, page_id)
            return _view(policy, record, target)

    async def delete(self, policy: AccessPolicy, page_id: UUID, *, if_match: str | None) -> None:
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, _target = await self._draft_for_write(uow, policy, page_id, if_match)
            await pages.delete(uow.session, organization_id, page_id)
            await self._journal(
                uow, policy, AuditOperation.PAGE_DELETED_DRAFT, "page", page_id,
                {"document_id": str(record.document_id)},
            )  # fmt: skip

    async def reorder(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        draft_page_ids: Sequence[UUID],
        *,
        on_commit: CommitHook[builtins.list[PageRecord]] | None = None,
    ) -> builtins.list[PageRecord]:
        """`draft_page_ids`: every draft the caller sees, in the new order (H-07)."""
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            document = await self._document(uow, policy, document_id, lock=True)
            policy.require(Permission.PAGE_DRAFT_WRITE, await load_target(uow, document))
            current = await pages.draft_positions(uow.session, policy, organization_id, document_id)
            moved = moved_positions(current, draft_page_ids)
            if moved:
                await pages.set_positions(uow.session, organization_id, moved)
                await self._journal(
                    uow, policy, AuditOperation.PAGE_REORDERED, "document", document_id,
                    {"moved": len(moved)},
                )  # fmt: skip
            drafts = await pages.read_many(
                uow.session, policy, organization_id, document_id, state="draft"
            )
            if on_commit is not None:
                await on_commit(uow, drafts)
        return drafts

    # --- Internals -------------------------------------------------------------------------

    async def _document(
        self, uow: UnitOfWork, policy: AccessPolicy, document_id: UUID, *, lock: bool = False
    ) -> DocumentRecord:
        organization_id, _ = member(policy)
        record = await documents.read(uow.session, policy, document_id, organization_id, lock=lock)
        if record is None:
            raise NotFoundError()
        return record

    async def _page(
        self, uow: UnitOfWork, policy: AccessPolicy, page_id: UUID, *, lock: bool = False
    ) -> PageRecord:
        organization_id, _ = member(policy)
        record = await pages.read(uow.session, policy, organization_id, page_id, lock=lock)
        if record is None:
            raise NotFoundError()
        return record

    async def _draft_for_write(
        self, uow: UnitOfWork, policy: AccessPolicy, page_id: UUID, if_match: str | None
    ) -> tuple[PageRecord, DocumentTarget]:
        found = await self._page(uow, policy, page_id)
        document = await self._document(uow, policy, found.document_id, lock=True)
        record = await self._page(uow, policy, page_id, lock=True)
        target = await load_target(uow, document)
        policy.require(Permission.PAGE_DRAFT_WRITE, target)
        check_if_match(if_match, etag_of(record.id, record.updated_at))
        if record.state != "draft":
            raise KimokoError(ErrorCode.PAGE_SEALED)  # INV-1
        return record, target

    async def _journal(
        self,
        uow: UnitOfWork,
        policy: AccessPolicy,
        operation: AuditOperation,
        object_type: str,
        object_id: UUID,
        details: dict[str, Any],
    ) -> None:
        await self._audit.append(
            uow, AuditActor.of(policy.context), operation, object_type, object_id, details
        )


def _columns(changes: dict[str, Any]) -> dict[str, Any]:
    columns = dict(changes)
    for name in ("title", "unsourced_accepted"):
        if name in columns and columns[name] is None:
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR, field_errors=[FieldError(name, "INVALID", "invalid")]
            )
    validate_labels(
        title=columns.get("title"),
        section_label=columns.get("section_label"),
        author_label=columns.get("author_label"),
    )
    if "date" in columns:
        value: PageDate = columns.pop("date") or UNDATED
        value = validate_date(value.start, value.end, value.precision)
        columns.update(
            page_date_start=value.start, page_date_end=value.end, date_precision=value.precision
        )
    return columns


def _view(policy: AccessPolicy, record: PageRecord, target: DocumentTarget) -> PageView:
    can = {"edit": record.state == "draft" and policy.can(Permission.PAGE_DRAFT_WRITE, target)}
    return PageView(record, etag_of(record.id, record.updated_at), can)


def _after(position: CursorPosition) -> tuple[int, int]:
    try:
        group, key = position.after
        return int(str(group)), int(str(key))
    except ValueError:
        raise KimokoError(ErrorCode.INVALID_CURSOR) from None
