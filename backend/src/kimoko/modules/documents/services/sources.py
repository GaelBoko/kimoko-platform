"""Sources and their links to blocks (API_SPECIFICATION.md §8.3, §8.7; E4.5a; R18, SEC-03, SEC-12).

The data belongs to `provenance`; the rights are here, because a source is only seen through the
blocks and pages of `documents`. A source is visible to its creator and through a block the caller
reads (H-34, ADR 0024): a reference cited in somebody's draft never leaks. The archived page a
source points to is given only to who may read it (SEC-03).

Linking is a write of the page (rights, `If-Match`, new `ETag`; the database touches the page).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, ids
from kimoko.core.audit import AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.etag import etag_of
from kimoko.core.idempotency import CommitHook
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.policies import SourceTarget
from kimoko.modules.documents.repositories import blocks, documents, pages
from kimoko.modules.documents.services.common import draft_for_write, journal, member, read_page
from kimoko.modules.documents.services.examination import SOURCE_REMOVED, reset_validation
from kimoko.modules.provenance.api import (
    MAX_SOURCES_PER_BLOCK,
    NewSource,
    SourceRecord,
    check_source_type,
    invalid_field,
    sources,
    validate_locator,
    validate_source,
)

__all__ = [
    "ArchivedPageRef",
    "LinkedView",
    "SourceListing",
    "SourceService",
    "SourceView",
    "block_sources",
]

_ENDPOINT = "GET /sources"


@dataclass(frozen=True, slots=True)
class ArchivedPageRef:
    document_id: UUID
    number: int


@dataclass(frozen=True, slots=True)
class SourceView:
    record: SourceRecord
    archived_page: ArchivedPageRef | None
    archived_page_hidden: bool  # it points to a page the caller may not read (SEC-03)


@dataclass(frozen=True, slots=True)
class LinkedView:
    source: SourceView
    locator: str | None


@dataclass(frozen=True, slots=True)
class WrittenLink:
    link: LinkedView
    etag: str  # of the page


@dataclass(frozen=True, slots=True)
class SourceListing:
    items: list[SourceView]
    next_cursor: str | None


async def _views(
    uow: UnitOfWork, policy: AccessPolicy, records: Sequence[SourceRecord]
) -> list[SourceView]:
    organization_id, _ = member(policy)
    wanted = [r.archived_page_id for r in records if r.archived_page_id is not None]
    readable = await pages.numbers_of(uow.session, policy, organization_id, wanted)
    views = []
    for record in records:
        found = readable.get(record.archived_page_id) if record.archived_page_id else None
        ref = None if found is None else ArchivedPageRef(*found)
        views.append(SourceView(record, ref, record.archived_page_id is not None and ref is None))
    return views


async def block_sources(
    uow: UnitOfWork, policy: AccessPolicy, block_ids: Sequence[UUID]
) -> dict[UUID, list[LinkedView]]:
    """Sources of blocks the caller was allowed to read."""
    organization_id, _ = member(policy)
    linked = await sources.of_blocks(uow.session, organization_id, block_ids)
    views = await _views(uow, policy, [item.source for item in linked])
    by_block: dict[UUID, list[LinkedView]] = {block_id: [] for block_id in block_ids}
    for item, view in zip(linked, views, strict=True):
        by_block[item.block_id].append(LinkedView(view, item.locator))
    return by_block


async def _find(uow: UnitOfWork, policy: AccessPolicy, source_id: UUID) -> SourceRecord | None:
    organization_id, user_id = member(policy)
    found = await sources.search(
        uow.session,
        organization_id,
        user_id,
        blocks.visible_ids(policy, organization_id),
        source_id=source_id,
        limit=1,
    )
    return found[0] if found else None


async def _create(uow: UnitOfWork, policy: AccessPolicy, source: NewSource) -> UUID:
    """The page a source points to must be one the caller reads, and be archived (INV-7)."""
    organization_id, user_id = member(policy)
    validate_source(source)
    if source.archived_page_id is not None:
        page = await pages.read(uow.session, policy, organization_id, source.archived_page_id)
        if page is None:
            raise invalid_field("archived_page_id", "UNKNOWN_PAGE")
        if page.state != "archived":
            raise KimokoError(ErrorCode.SOURCE_PAGE_NOT_ARCHIVED)
    source_id = ids.new_id()
    await sources.insert(
        uow.session,
        source_id=source_id,
        organization_id=organization_id,
        created_by=user_id,
        source=source,
    )
    await journal(
        uow, policy, AuditOperation.SOURCE_CREATED, "source", source_id,
        {"source_type": source.source_type},
    )  # fmt: skip
    return source_id


class SourceService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec) -> None:
        self._sessions = sessions
        self._cursors = cursors

    async def create(
        self,
        policy: AccessPolicy,
        source: NewSource,
        *,
        on_commit: CommitHook[SourceView] | None = None,
    ) -> SourceView:
        organization_id, user_id = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            invited = await documents.has_invitation(uow.session, organization_id, user_id)
            policy.require(Permission.SOURCE_CREATE, SourceTarget(organization_id, invited))
            source_id = await _create(uow, policy, source)
            view = await self._view(uow, policy, source_id)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def get(self, policy: AccessPolicy, source_id: UUID) -> SourceView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            return await self._view(uow, policy, source_id)

    async def search(
        self,
        policy: AccessPolicy,
        *,
        q: str | None,
        source_type: str | None,
        limit: int,
        cursor: str | None,
    ) -> SourceListing:
        organization_id, user_id = member(policy)
        if source_type is not None:
            check_source_type(source_type)
        scope = query_scope(
            _ENDPOINT, org=str(organization_id), user=str(user_id), q=q, type=source_type
        )
        after = None if cursor is None else _after(self._cursors.decode(cursor, scope=scope))
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            rows = await sources.search(
                uow.session,
                organization_id,
                user_id,
                blocks.visible_ids(policy, organization_id),
                contains=q,
                source_type=source_type,
                after=after,
                limit=limit + 1,
            )
            items = await _views(uow, policy, rows[:limit])
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1]
            marker = (last.created_at.isoformat(), str(last.id))
            next_cursor = self._cursors.encode(CursorPosition(scope, marker))
        return SourceListing(items, next_cursor)

    async def confirm_type(
        self,
        policy: AccessPolicy,
        source_id: UUID,
        source_type: str,
        *,
        on_commit: CommitHook[SourceView] | None = None,
    ) -> SourceView:
        """The archivist confirms or corrects the proposed type, also after archiving."""
        organization_id, user_id = member(policy)
        check_source_type(source_type)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record = await _find(uow, policy, source_id)
            if record is None:
                raise NotFoundError()
            policy.require(Permission.SOURCE_TYPE_CONFIRM)
            await sources.confirm_type(
                uow.session,
                organization_id,
                source_id,
                source_type=source_type,
                confirmed_by=user_id,
                confirmed_at=clock.now(),
            )
            await journal(
                uow, policy, AuditOperation.SOURCE_TYPE_CONFIRMED, "source", source_id,
                {"source_type": source_type, "previous": record.source_type},
            )  # fmt: skip
            view = await self._view(uow, policy, source_id)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def link(
        self,
        policy: AccessPolicy,
        block_id: UUID,
        *,
        source_id: UUID | None,
        source: NewSource | None,
        locator: str | None,
        if_match: str | None,
        on_commit: CommitHook[WrittenLink] | None = None,
    ) -> WrittenLink:
        """Cite an existing source (`source_id`) or a new one (`source`), exactly one."""
        organization_id, _ = member(policy)
        if (source_id is None) == (source is None):
            raise invalid_field("source_id")
        validate_locator(locator)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            page_id = await self._page_of(uow, policy, block_id)
            page, _document, target = await draft_for_write(uow, policy, page_id, if_match)
            if await blocks.page_of(uow.session, organization_id, block_id) != page_id:
                raise NotFoundError()  # deleted before the lock of the page
            count = await sources.linked_count(uow.session, organization_id, block_id)
            if count >= MAX_SOURCES_PER_BLOCK:
                raise invalid_field("source_id", "TOO_MANY")
            if source is not None:
                policy.require(Permission.SOURCE_CREATE, target)
                cited = await _create(uow, policy, source)
            else:
                assert source_id is not None
                if await _find(uow, policy, source_id) is None:
                    # Absent and hidden sources look alike.
                    raise invalid_field("source_id", "UNKNOWN_SOURCE")
                cited = source_id
            if not await sources.link(uow.session, organization_id, block_id, cited, locator):
                raise invalid_field("source_id", "ALREADY_LINKED")
            await self._journal(uow, policy, page.document_id, page_id, "source_linked",
                                block_id, cited)  # fmt: skip
            written = WrittenLink(
                LinkedView(await self._view(uow, policy, cited), locator),
                await self._etag(uow, policy, page_id),
            )
            if on_commit is not None:
                await on_commit(uow, written)
        return written

    async def unlink(
        self, policy: AccessPolicy, block_id: UUID, source_id: UUID, *, if_match: str | None
    ) -> str:
        """The source itself stays, but the block is no longer examined (H-35).

        Returns the new `ETag` of the page."""
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            page_id = await self._page_of(uow, policy, block_id)
            page, _document, _target = await draft_for_write(uow, policy, page_id, if_match)
            if not await sources.unlink(uow.session, organization_id, block_id, source_id):
                raise NotFoundError()
            records = await blocks.read_many(uow.session, organization_id, page_id)
            block = next(r for r in records if r.id == block_id)
            await reset_validation(uow, policy, block, SOURCE_REMOVED)
            await self._journal(uow, policy, page.document_id, page_id, "source_unlinked",
                                block_id, source_id)  # fmt: skip
            return await self._etag(uow, policy, page_id)

    # --- Internals -------------------------------------------------------------------------

    async def _view(self, uow: UnitOfWork, policy: AccessPolicy, source_id: UUID) -> SourceView:
        record = await _find(uow, policy, source_id)
        if record is None:
            raise NotFoundError()
        return (await _views(uow, policy, [record]))[0]

    async def _page_of(self, uow: UnitOfWork, policy: AccessPolicy, block_id: UUID) -> UUID:
        organization_id, _ = member(policy)
        page_id = await blocks.page_of(uow.session, organization_id, block_id)
        if page_id is None:
            raise NotFoundError()
        return page_id

    async def _etag(self, uow: UnitOfWork, policy: AccessPolicy, page_id: UUID) -> str:
        page = await read_page(uow, policy, page_id)
        return etag_of(page.id, page.updated_at)

    async def _journal(
        self,
        uow: UnitOfWork,
        policy: AccessPolicy,
        document_id: UUID,
        page_id: UUID,
        change: str,
        block_id: UUID,
        source_id: UUID,
    ) -> None:
        details = {
            "document_id": str(document_id),
            "change": change,
            "block_id": str(block_id),
            "source_id": str(source_id),
        }
        await journal(uow, policy, AuditOperation.PAGE_DRAFT_UPDATED, "page", page_id, details)


def _after(position: CursorPosition) -> tuple[datetime, UUID]:
    try:
        created, source_id = position.after
        return datetime.fromisoformat(str(created)), UUID(str(source_id))
    except ValueError:
        raise KimokoError(ErrorCode.INVALID_CURSOR) from None
