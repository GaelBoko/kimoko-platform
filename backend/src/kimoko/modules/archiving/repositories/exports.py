"""`app.document_export` (DATABASE_DESIGN.md §10, ADR 0093). The only code that knows the table.

RLS: the organisation and, for a user, their own exports only; a worker (no user) sees them all.
The transitions and the terminal states are the trigger's.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["ExportRow", "insert", "mark_building", "mark_failed", "mark_ready", "read"]

_INSERT: Final = text(
    "INSERT INTO app.document_export (id, organization_id, document_id, requested_by,"
    " requested_at) VALUES (:id, :org, :document, :by, :at)"
)
_READ: Final = (
    "SELECT id, document_id, requested_by, requested_at, state::text, file_id, package_sha256,"
    " size_bytes, error_code, ready_at, expires_at FROM app.document_export"
    " WHERE organization_id = :org AND id = :id"
)
_BUILDING: Final = text(
    "UPDATE app.document_export SET state = 'building' WHERE organization_id = :org AND id = :id"
)
_READY: Final = text(
    "UPDATE app.document_export SET state = 'ready', file_id = :file, package_sha256 = :sha256,"
    " size_bytes = :size, ready_at = :at, expires_at = :expires"
    " WHERE organization_id = :org AND id = :id"
)
_FAILED: Final = text(
    "UPDATE app.document_export SET state = 'failed', error_code = :code, ended_at = :at"
    " WHERE organization_id = :org AND id = :id"
)


@dataclass(frozen=True, slots=True)
class ExportRow:
    id: UUID
    document_id: UUID
    requested_by: UUID
    requested_at: datetime
    state: str
    file_id: UUID | None = None
    package_sha256: str | None = None
    size_bytes: int | None = None  # of the ZIP in clear
    error_code: str | None = None
    ready_at: datetime | None = None
    expires_at: datetime | None = None


async def insert(session: AsyncSession, organization_id: UUID, row: ExportRow) -> None:
    await session.execute(
        _INSERT,
        {
            "id": row.id,
            "org": organization_id,
            "document": row.document_id,
            "by": row.requested_by,
            "at": row.requested_at,
        },
    )


async def read(
    session: AsyncSession, organization_id: UUID, export_id: UUID, *, lock: bool = False
) -> ExportRow | None:
    sql = _READ + (" FOR UPDATE" if lock else "")
    row = (await session.execute(text(sql), {"org": organization_id, "id": export_id})).first()
    return None if row is None else ExportRow(*row)


async def mark_building(session: AsyncSession, organization_id: UUID, export_id: UUID) -> None:
    await session.execute(_BUILDING, {"org": organization_id, "id": export_id})


async def mark_ready(
    session: AsyncSession,
    organization_id: UUID,
    export_id: UUID,
    *,
    file_id: UUID,
    sha256: str,
    size_bytes: int,
    at: datetime,
    expires_at: datetime,
) -> None:
    await session.execute(
        _READY,
        {
            "org": organization_id,
            "id": export_id,
            "file": file_id,
            "sha256": sha256,
            "size": size_bytes,
            "at": at,
            "expires": expires_at,
        },
    )


async def mark_failed(
    session: AsyncSession, organization_id: UUID, export_id: UUID, *, code: str, at: datetime
) -> None:
    values = {"org": organization_id, "id": export_id, "code": code, "at": at}
    await session.execute(_FAILED, values)
