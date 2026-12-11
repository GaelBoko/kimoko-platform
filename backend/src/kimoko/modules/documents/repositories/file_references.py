"""Which files the blocks and pages point at (E5.7b)."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_REFERENCED = text(
    "SELECT file_id AS id FROM app.block WHERE organization_id = :org AND file_id = ANY(:ids)"
    " UNION SELECT archival_file_id FROM app.page"
    " WHERE organization_id = :org AND archival_file_id = ANY(:ids)"
)


async def among(
    session: AsyncSession, organization_id: UUID, file_ids: Sequence[UUID]
) -> set[UUID]:
    rows = await session.execute(_REFERENCED, {"org": organization_id, "ids": list(file_ids)})
    return {row.id for row in rows}
