"""Reads of `app.fixity_check` for the integrity reports (E13.2b). Identifiers, copy, date and
outcome only: never a hash, a key or any content."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["CopyCoverage", "FixityRow", "archive_file_count", "coverage", "read_many"]


@dataclass(frozen=True, slots=True)
class FixityRow:
    id: UUID
    file_object_id: UUID
    copy_location: str
    checked_at: datetime
    outcome: str


@dataclass(frozen=True, slots=True)
class CopyCoverage:
    copy_location: str
    checked_files: int
    failed_files: int
    last_checked_at: datetime | None


_LIST = text(
    "SELECT id, file_object_id, copy_location, checked_at, outcome FROM app.fixity_check"
    " WHERE organization_id = :org"
    " AND (CAST(:since AS timestamptz) IS NULL OR checked_at >= :since)"
    " AND (CAST(:outcome AS text) IS NULL OR outcome = :outcome)"
    " AND (CAST(:after_at AS timestamptz) IS NULL OR (checked_at, id) < (:after_at, :after_id))"
    " ORDER BY checked_at DESC, id DESC LIMIT :limit"
)
_COVERAGE = text(
    "SELECT c.copy_location,"
    " count(DISTINCT c.file_object_id) FILTER (WHERE c.checked_at >= :since) AS checked_files,"
    " count(DISTINCT c.file_object_id) FILTER (WHERE c.checked_at >= :since"
    "   AND c.outcome <> 'ok') AS failed_files,"
    " max(c.checked_at) AS last_checked_at"
    " FROM app.fixity_check c JOIN app.file_object f ON f.id = c.file_object_id"
    " WHERE c.organization_id = :org AND f.bucket = 'archive' GROUP BY c.copy_location"
)
_ARCHIVE_FILES = text(
    "SELECT count(*) FROM app.file_object WHERE organization_id = :org AND bucket = 'archive'"
)


async def read_many(
    session: AsyncSession,
    organization_id: UUID,
    *,
    since: datetime | None,
    outcome: str | None,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[FixityRow]:
    params = {
        "org": organization_id,
        "since": since,
        "outcome": outcome,
        "after_at": after[0] if after else None,
        "after_id": after[1] if after else None,
        "limit": limit,
    }
    rows = (await session.execute(_LIST, params)).all()
    return [
        FixityRow(r.id, r.file_object_id, r.copy_location, r.checked_at, r.outcome) for r in rows
    ]


async def coverage(
    session: AsyncSession, organization_id: UUID, *, since: datetime
) -> list[CopyCoverage]:
    rows = (await session.execute(_COVERAGE, {"org": organization_id, "since": since})).all()
    return [
        CopyCoverage(r.copy_location, r.checked_files, r.failed_files, r.last_checked_at)
        for r in rows
    ]


async def archive_file_count(session: AsyncSession, organization_id: UUID) -> int:
    return int((await session.execute(_ARCHIVE_FILES, {"org": organization_id})).scalar_one())
