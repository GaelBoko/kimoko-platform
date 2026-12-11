"""`app.upload` (DATABASE_DESIGN.md §7, DB-09; E3.3). The only code that knows the table.

RLS shows a creator their own uploads only (`upload_creator`); the queries name the organisation
as well. Only `file_id`, `scan_state` and `completed_at` change after the insert.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.ingestion.domain.uploads import UploadPurpose
from kimoko.modules.storage.api import ScanState


@dataclass(frozen=True, slots=True)
class UploadRecord:
    id: UUID
    organization_id: UUID
    purpose: UploadPurpose
    filename: str
    announced_media_type: str
    announced_size: int
    announced_sha256: str
    s3_upload_id: str
    working_key: str
    part_size: int
    file_id: UUID | None
    scan_state: ScanState
    completed_at: datetime | None
    expires_at: datetime
    created_by: UUID

    @property
    def part_count(self) -> int:
        return -(-self.announced_size // self.part_size)


# Constant column list (no input is interpolated).
_SELECT = (
    "SELECT id, organization_id, purpose, filename, announced_media_type, announced_size,"
    " announced_sha256, s3_upload_id, working_key, part_size, file_id, scan_state, completed_at,"
    " expires_at, created_by FROM app.upload"
)
_INSERT = text(
    "INSERT INTO app.upload (id, organization_id, purpose, filename, announced_media_type,"
    " announced_size, announced_sha256, s3_upload_id, working_key, part_size, expires_at,"
    " created_by) VALUES (:id, :org, :purpose, :filename, :media_type, :size, :sha256,"
    " :s3_upload_id, :working_key, :part_size, :expires_at, :created_by)"
)
_BY_ID = text(_SELECT + " WHERE id = :id AND organization_id = :org AND created_by = :user")
_BY_ID_LOCKED = text(
    _SELECT + " WHERE id = :id AND organization_id = :org AND created_by = :user FOR UPDATE"
)
_COMPLETE = text(
    "UPDATE app.upload SET completed_at = :now WHERE id = :id AND organization_id = :org"
    " AND completed_at IS NULL"
)
_BY_ID_WORKER = text(_SELECT + " WHERE id = :id AND organization_id = :org FOR UPDATE")
_SET_STATE = text(
    "UPDATE app.upload SET scan_state = CAST(:state AS app.scan_state), file_id = :file_id"
    " WHERE id = :id AND organization_id = :org"
)


def _record(row: Row[Any]) -> UploadRecord:
    return UploadRecord(
        id=row.id,
        organization_id=row.organization_id,
        purpose=UploadPurpose(row.purpose),
        filename=row.filename,
        announced_media_type=row.announced_media_type,
        announced_size=row.announced_size,
        announced_sha256=row.announced_sha256,
        s3_upload_id=row.s3_upload_id,
        working_key=row.working_key,
        part_size=row.part_size,
        file_id=row.file_id,
        scan_state=ScanState(row.scan_state),
        completed_at=row.completed_at,
        expires_at=row.expires_at,
        created_by=row.created_by,
    )


async def insert(
    session: AsyncSession,
    *,
    upload_id: UUID,
    organization_id: UUID,
    purpose: UploadPurpose,
    filename: str,
    media_type: str,
    size_bytes: int,
    sha256: str,
    s3_upload_id: str,
    working_key: str,
    part_size: int,
    expires_at: datetime,
    created_by: UUID,
) -> None:
    await session.execute(
        _INSERT,
        {
            "id": upload_id,
            "org": organization_id,
            "purpose": purpose.value,
            "filename": filename,
            "media_type": media_type,
            "size": size_bytes,
            "sha256": sha256,
            "s3_upload_id": s3_upload_id,
            "working_key": working_key,
            "part_size": part_size,
            "expires_at": expires_at,
            "created_by": created_by,
        },
    )


async def get(
    session: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
    upload_id: UUID,
    *,
    lock: bool = False,
) -> UploadRecord | None:
    query = _BY_ID_LOCKED if lock else _BY_ID
    row = (
        await session.execute(query, {"id": upload_id, "org": organization_id, "user": user_id})
    ).first()
    return None if row is None else _record(row)


async def mark_completed(
    session: AsyncSession, organization_id: UUID, upload_id: UUID, now: datetime
) -> None:
    await session.execute(_COMPLETE, {"id": upload_id, "org": organization_id, "now": now})


async def get_for_worker(
    session: AsyncSession, organization_id: UUID, upload_id: UUID
) -> UploadRecord | None:
    """The upload of the organisation, whoever created it: the worker has no user, and the
    creator policy lets a session without user see the whole organisation (E3.3c)."""
    row = (await session.execute(_BY_ID_WORKER, {"id": upload_id, "org": organization_id})).first()
    return None if row is None else _record(row)


async def set_state(
    session: AsyncSession,
    organization_id: UUID,
    upload_id: UUID,
    state: ScanState,
    *,
    file_id: UUID | None = None,
) -> None:
    await session.execute(
        _SET_STATE,
        {"id": upload_id, "org": organization_id, "state": state.value, "file_id": file_id},
    )


_HAS_FILE = text(
    "SELECT 1 FROM app.upload WHERE organization_id = :org AND created_by = :user"
    " AND file_id = :file AND purpose = :purpose LIMIT 1"
)


async def has_file(
    session: AsyncSession, organization_id: UUID, user_id: UUID, file_id: UUID, purpose: str
) -> bool:
    params = {"org": organization_id, "user": user_id, "file": file_id, "purpose": purpose}
    return (await session.execute(_HAS_FILE, params)).first() is not None


_SENT_SINCE = text(
    "SELECT DISTINCT file_id FROM app.upload WHERE organization_id = :org"
    " AND file_id = ANY(:ids) AND COALESCE(completed_at, created_at) > :since"
)


async def sent_since(
    session: AsyncSession, organization_id: UUID, file_ids: Sequence[UUID], since: datetime
) -> set[UUID]:
    params = {"org": organization_id, "ids": list(file_ids), "since": since}
    return {row.file_id for row in await session.execute(_SENT_SINCE, params)}
