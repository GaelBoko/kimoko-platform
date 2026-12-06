"""`app.fixity_check` (DATABASE_DESIGN.md §13.4; E3.6). Append-only: only `insert` and reads."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import clock
from kimoko.core.ids import new_id

__all__ = ["FixityRecord", "insert", "last_for"]


@dataclass(frozen=True, slots=True)
class FixityRecord:
    id: UUID
    file_object_id: UUID
    copy_location: str
    checked_at: datetime
    outcome: str
    observed_sha256: str | None


_INSERT = text(
    "INSERT INTO app.fixity_check (id, organization_id, file_object_id, copy_location,"
    " checked_at, outcome, observed_sha256) VALUES (:id, :org, :file, :copy, :at, :outcome,"
    " :observed)"
)
_LAST = text(
    "SELECT id, file_object_id, copy_location, checked_at, outcome, observed_sha256"
    " FROM app.fixity_check WHERE organization_id = :org AND file_object_id = :file"
    " ORDER BY checked_at DESC LIMIT 1"
)


async def insert(
    session: AsyncSession,
    organization_id: UUID,
    file_id: UUID,
    *,
    copy_location: str,
    outcome: str,
    observed_sha256: str | None,
) -> UUID:
    row_id = new_id()
    await session.execute(
        _INSERT,
        {
            "id": row_id,
            "org": organization_id,
            "file": file_id,
            "copy": copy_location,
            "at": clock.now(),
            "outcome": outcome,
            "observed": observed_sha256,
        },
    )
    return row_id


async def last_for(
    session: AsyncSession, organization_id: UUID, file_id: UUID
) -> FixityRecord | None:
    row = (await session.execute(_LAST, {"org": organization_id, "file": file_id})).first()
    if row is None:
        return None
    return FixityRecord(
        row.id,
        row.file_object_id,
        row.copy_location,
        row.checked_at,
        row.outcome,
        row.observed_sha256,
    )
