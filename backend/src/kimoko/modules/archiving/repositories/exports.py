"""`app.document_export` (DATABASE_DESIGN.md §10, ADR 0093). The only code that knows the table.

RLS: the organisation and, for a user, their own exports only; a worker (no user) sees them all.
The transitions and the terminal states are the trigger's.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "ExportRow",
    "due",
    "ended_files",
    "insert",
    "mark_building",
    "mark_ended",
    "mark_failed",
    "mark_ready",
    "read",
    "ready_of_document",
]

_INSERT: Final = text(
    "INSERT INTO app.document_export (id, organization_id, document_id, requested_by,"
    " requested_at) VALUES (:id, :org, :document, :by, :at)"
)
_SELECT: Final = (
    "SELECT id, document_id, requested_by, requested_at, state::text, file_id, package_sha256,"
    " size_bytes, error_code, ready_at, expires_at FROM app.document_export"
    " WHERE organization_id = :org"
)
_READ: Final = _SELECT + " AND id = :id"
_READY_OF_DOCUMENT: Final = text(
    _SELECT + " AND document_id = :document AND state = 'ready' ORDER BY id FOR UPDATE"
)
_DUE: Final = text(
    "SELECT id FROM app.document_export WHERE organization_id = :org"
    " AND ((state = 'ready' AND expires_at <= :now)"
    " OR (state = 'requested' AND requested_at <= :before)) ORDER BY id"
)
_ENDED: Final = text(
    "UPDATE app.document_export SET state = CAST(:state AS app.document_export_state),"
    " ended_at = :at WHERE organization_id = :org AND id = :id"
)
_ENDED_FILES: Final = text(
    "SELECT file_id FROM app.document_export WHERE organization_id = :org"
    " AND state IN ('expired', 'revoked') AND file_id = ANY(:files)"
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
    session: AsyncSession,
    organization_id: UUID,
    export_id: UUID,
    *,
    lock: bool = False,
    skip_locked: bool = False,
) -> ExportRow | None:
    """`skip_locked`: `None` as well when another transaction holds the row."""
    sql = _READ + (" FOR UPDATE" if lock else "") + (" SKIP LOCKED" if skip_locked else "")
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


async def mark_ended(
    session: AsyncSession,
    organization_id: UUID,
    export_id: UUID,
    *,
    state: Literal["expired", "revoked"],
    at: datetime,
) -> None:
    values = {"org": organization_id, "id": export_id, "state": state, "at": at}
    await session.execute(_ENDED, values)


async def ready_of_document(
    session: AsyncSession, organization_id: UUID, document_id: UUID
) -> list[ExportRow]:
    """Locked until the end of the transaction."""
    params = {"org": organization_id, "document": document_id}
    return [ExportRow(*row) for row in await session.execute(_READY_OF_DOCUMENT, params)]


async def due(
    session: AsyncSession, organization_id: UUID, *, now: datetime, before: datetime
) -> list[UUID]:
    """The `ready` exports past their time and those still `requested` since `before`."""
    params = {"org": organization_id, "now": now, "before": before}
    return list((await session.execute(_DUE, params)).scalars())


async def ended_files(
    session: AsyncSession, organization_id: UUID, file_ids: Sequence[UUID]
) -> list[UUID]:
    """Those of `file_ids` that are the package of an expired or revoked export."""
    params = {"org": organization_id, "files": list(file_ids)}
    return list((await session.execute(_ENDED_FILES, params)).scalars())
