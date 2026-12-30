"""What the private zone recorded of the publications (DATABASE_DESIGN.md §12), read back by
`publisher rebuild` (E11.3c, ADR 0073): the public zone is derived from these rows alone.

Run as `app_rw` in a `UnitOfWork` of the organisation (RLS, INV-5). Only `published`
publications are rebuilt: a `suspended`, `withdrawn` or `expired` one is absent from the public
zone (ADR 0073, decision 2). Withdrawn pages and deleted files (H-23) are left out; a page taken
out by its withdrawal (H-02, E12.4b2) comes back as its notice (`recorded_notices`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "RecordedFile",
    "RecordedNotice",
    "RecordedPage",
    "RecordedPublication",
    "lock_published",
    "published_ids",
    "recorded_files",
    "recorded_notices",
    "recorded_object_keys",
    "recorded_pages",
]

_PUBLISHED: Final = text(
    "SELECT id FROM app.publication WHERE organization_id = :org AND state = 'published'"
    " ORDER BY id"
)
_LOCK: Final = text(
    "SELECT id, request_id, document_id, public_slug, published_at, expires_at, download_terms"
    " FROM app.publication WHERE organization_id = :org AND id = :id"
    " AND state = 'published' FOR UPDATE"
)
_PAGES: Final = text(
    "SELECT id, source_page_id, public_number, included_block_ids, public_sha256"
    " FROM app.publication_page WHERE organization_id = :org AND publication_id = :id"
    " AND withdrawn_at IS NULL ORDER BY public_number"
)
_FILES: Final = text(
    "SELECT r.publication_page_id, r.kind, r.block_id, r.public_object_key, r.sha256"
    " FROM app.public_representation r"
    " JOIN app.publication_page p ON p.id = r.publication_page_id"
    " WHERE r.organization_id = :org AND p.publication_id = :id AND r.deleted_at IS NULL"
    " AND p.withdrawn_at IS NULL"
)
_KEYS: Final = text(
    "SELECT r.public_object_key FROM app.public_representation r"
    " JOIN app.publication_page p ON p.id = r.publication_page_id"
    " JOIN app.publication u ON u.id = p.publication_id"
    " WHERE r.organization_id = :org AND u.state = 'published' AND r.deleted_at IS NULL"
    " AND p.withdrawn_at IS NULL"
)

# A page removed by its withdrawal: the history says so (`PAGE_REMOVED`, cause `page_withdrawn`),
# unlike a page removed by a revoked consent, which leaves no notice (ADR 0087).
_NOTICES: Final = text(
    "SELECT p.id, p.source_page_id, p.public_number, p.withdrawn_at"
    " FROM app.publication_page p WHERE p.organization_id = :org AND p.publication_id = :id"
    " AND p.withdrawn_at IS NOT NULL AND EXISTS (SELECT 1 FROM app.publication_history h"
    " WHERE h.organization_id = :org AND h.publication_id = :id AND h.event = 'PAGE_REMOVED'"
    " AND h.details ->> 'cause' = 'page_withdrawn'"
    " AND h.details ->> 'page_id' = p.source_page_id::text)"
    " ORDER BY p.withdrawn_at, p.public_number"
)


@dataclass(frozen=True, slots=True)
class RecordedPublication:
    id: UUID
    request_id: UUID
    document_id: UUID
    public_slug: str
    published_at: datetime
    expires_at: datetime | None
    download_terms: str


@dataclass(frozen=True, slots=True)
class RecordedPage:
    id: UUID  # = `pub.page.id`
    source_page_id: UUID
    number: int
    included_block_ids: tuple[UUID, ...]  # empty = the whole page
    public_sha256: str


@dataclass(frozen=True, slots=True)
class RecordedNotice:
    id: UUID  # = `pub.page.id`
    source_page_id: UUID
    number: int
    removed_at: datetime


@dataclass(frozen=True, slots=True)
class RecordedFile:
    publication_page_id: UUID
    kind: str
    block_id: UUID | None
    public_object_key: str
    sha256: str


async def published_ids(session: AsyncSession, organization_id: UUID) -> list[UUID]:
    rows = await session.execute(_PUBLISHED, {"org": organization_id})
    return [row[0] for row in rows]


async def lock_published(
    session: AsyncSession, organization_id: UUID, publication_id: UUID
) -> RecordedPublication | None:
    """The publication, locked until the end of the transaction; None if no longer `published`."""
    row = (
        await session.execute(_LOCK, {"org": organization_id, "id": publication_id})
    ).one_or_none()
    return None if row is None else RecordedPublication(*row)


async def recorded_pages(
    session: AsyncSession, organization_id: UUID, publication_id: UUID
) -> list[RecordedPage]:
    rows = await session.execute(_PAGES, {"org": organization_id, "id": publication_id})
    return [
        RecordedPage(row[0], row[1], row[2], tuple(row[3]), str(row[4]).strip()) for row in rows
    ]


async def recorded_files(
    session: AsyncSession, organization_id: UUID, publication_id: UUID
) -> list[RecordedFile]:
    rows = await session.execute(_FILES, {"org": organization_id, "id": publication_id})
    return [RecordedFile(row[0], row[1], row[2], row[3], str(row[4]).strip()) for row in rows]


async def recorded_object_keys(session: AsyncSession, organization_id: UUID) -> set[str]:
    """The keys of every file of the `published` publications: what the bucket keeps."""
    rows = await session.execute(_KEYS, {"org": organization_id})
    return {row[0] for row in rows}


async def recorded_notices(
    session: AsyncSession, organization_id: UUID, publication_id: UUID
) -> list[RecordedNotice]:
    """The pages of the publication shown as the notice of their withdrawal, oldest first."""
    rows = await session.execute(_NOTICES, {"org": organization_id, "id": publication_id})
    return [RecordedNotice(row[0], row[1], row[2], row[3]) for row in rows]
