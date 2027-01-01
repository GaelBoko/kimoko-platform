"""`app.file_object` (DATABASE_DESIGN.md §7; E3.1). The only code that knows the table.

Rows are written once; only `scan_state`, `format_details` and `purged_at` change afterwards (the
grants, `trg_file_object_scan_state` and `trg_file_object_purge` enforce it). RLS scopes every
query to the active organisation.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.storage.domain.keys import Bucket, FileRole, ScanState

# Constant column list shared by the two reads (no input is interpolated).
_SELECT = (
    "SELECT id, organization_id, bucket, object_key, role, media_type, size_bytes, sha256,"
    " encryption, scan_state, format_details, created_at, created_by, purged_at"
    " FROM app.file_object"
)


@dataclass(frozen=True, slots=True)
class FileRecord:
    id: UUID
    organization_id: UUID
    bucket: Bucket
    object_key: str
    role: FileRole
    media_type: str
    size_bytes: int
    sha256: str
    encryption: str
    scan_state: ScanState
    format_details: dict[str, Any]
    created_at: datetime
    created_by: UUID | None
    purged_at: datetime | None = None  # the object of `working` is gone (ADR 0038)


def _record(row: Row[Any]) -> FileRecord:
    return FileRecord(
        id=row.id,
        organization_id=row.organization_id,
        bucket=Bucket(row.bucket),
        object_key=row.object_key,
        role=FileRole(row.role),
        media_type=row.media_type,
        size_bytes=row.size_bytes,
        sha256=row.sha256,
        encryption=row.encryption,
        scan_state=ScanState(row.scan_state),
        format_details=dict(row.format_details),
        created_at=row.created_at,
        created_by=row.created_by,
        purged_at=row.purged_at,
    )


# `ON CONFLICT DO NOTHING` makes the content-addressed write idempotent: same key, same content.
_INSERT = text(
    "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
    " size_bytes, sha256, encryption, created_by)"
    " VALUES (:id, :org, CAST(:bucket AS app.storage_bucket), :key, CAST(:role AS app.file_role),"
    " :media_type, :size, :sha256, :encryption, :created_by)"
    " ON CONFLICT (organization_id, bucket, object_key) DO NOTHING"
)
_BY_ID = text(_SELECT + " WHERE id = :id AND organization_id = :org")
_BY_KEY = text(
    _SELECT + " WHERE organization_id = :org AND bucket = CAST(:bucket AS app.storage_bucket)"
    " AND object_key = :key"
)
_REFERENCED = text(
    "SELECT object_key FROM app.file_object WHERE organization_id = :org"
    " AND bucket = 'archive' AND object_key = ANY(:keys)"
)
_SET_SCAN = text(
    "UPDATE app.file_object SET scan_state = CAST(:state AS app.scan_state)"
    " WHERE id = :id AND organization_id = :org"
)


async def insert(
    session: AsyncSession,
    *,
    file_id: UUID,
    organization_id: UUID,
    bucket: Bucket,
    key: str,
    role: FileRole,
    media_type: str,
    size_bytes: int,
    sha256: str,
    encryption: str,
    created_by: UUID | None,
) -> None:
    await session.execute(
        _INSERT,
        {
            "id": file_id,
            "org": organization_id,
            "bucket": bucket.value,
            "key": key,
            "role": role.value,
            "media_type": media_type,
            "size": size_bytes,
            "sha256": sha256,
            "encryption": encryption,
            "created_by": created_by,
        },
    )


async def by_id(session: AsyncSession, organization_id: UUID, file_id: UUID) -> FileRecord | None:
    row = (await session.execute(_BY_ID, {"id": file_id, "org": organization_id})).first()
    return None if row is None else _record(row)


async def by_key(
    session: AsyncSession, organization_id: UUID, bucket: Bucket, key: str
) -> FileRecord | None:
    params = {"org": organization_id, "bucket": bucket.value, "key": key}
    row = (await session.execute(_BY_KEY, params)).first()
    return None if row is None else _record(row)


async def set_scan_state(
    session: AsyncSession, organization_id: UUID, file_id: UUID, state: ScanState
) -> None:
    await session.execute(_SET_SCAN, {"id": file_id, "org": organization_id, "state": state.value})


_BY_IDS = text(_SELECT + " WHERE organization_id = :org AND id = ANY(:ids)")


async def by_ids(
    session: AsyncSession, organization_id: UUID, file_ids: Sequence[UUID]
) -> list[FileRecord]:
    params = {"org": organization_id, "ids": list(file_ids)}
    return [_record(row) for row in (await session.execute(_BY_IDS, params)).all()]


async def referenced_archive_keys(
    session: AsyncSession, organization_id: UUID, keys: Sequence[str]
) -> set[str]:
    """Those of `keys` that a record of the organisation points at, in the archive."""
    rows = await session.execute(_REFERENCED, {"org": organization_id, "keys": list(keys)})
    return {row.object_key for row in rows}


# Locks: attaching a file takes it shared, purging or rewriting its object takes it exclusive.
_SHARE = text(_SELECT + " WHERE id = :id AND organization_id = :org FOR SHARE")
_FOR_UPDATE = text(_SELECT + " WHERE id = :id AND organization_id = :org FOR UPDATE")
_KEY_FOR_UPDATE = text(
    _SELECT + " WHERE organization_id = :org AND bucket = CAST(:bucket AS app.storage_bucket)"
    " AND object_key = :key FOR UPDATE"
)
_PURGEABLE = text(
    _SELECT + " WHERE organization_id = :org AND bucket = 'working' AND purged_at IS NULL"
    " AND CAST(role AS text) = :role AND created_at <= :before AND id > :after"
    " ORDER BY id LIMIT :limit"
)
_UNPURGED = text(
    "SELECT id FROM app.file_object WHERE organization_id = :org AND bucket = 'working'"
    " AND purged_at IS NULL AND CAST(role AS text) = :role ORDER BY id"
)
_SET_PURGED = text(
    "UPDATE app.file_object SET purged_at = :at WHERE id = :id AND organization_id = :org"
)


async def share(session: AsyncSession, organization_id: UUID, file_id: UUID) -> FileRecord | None:
    row = (await session.execute(_SHARE, {"id": file_id, "org": organization_id})).first()
    return None if row is None else _record(row)


async def lock(session: AsyncSession, organization_id: UUID, file_id: UUID) -> FileRecord | None:
    row = (await session.execute(_FOR_UPDATE, {"id": file_id, "org": organization_id})).first()
    return None if row is None else _record(row)


async def lock_key(session: AsyncSession, organization_id: UUID, bucket: Bucket, key: str) -> None:
    params = {"org": organization_id, "bucket": bucket.value, "key": key}
    await session.execute(_KEY_FOR_UPDATE, params)


async def purgeable(
    session: AsyncSession,
    organization_id: UUID,
    role: FileRole,
    *,
    before: datetime,
    after: UUID,
    limit: int,
) -> list[FileRecord]:
    """Files of `working` of this role recorded before `before`, not purged yet, by id."""
    params = {
        "org": organization_id,
        "role": role.value,
        "before": before,
        "after": after,
        "limit": limit,
    }
    return [_record(row) for row in (await session.execute(_PURGEABLE, params)).all()]


async def unpurged_ids(session: AsyncSession, organization_id: UUID, role: FileRole) -> list[UUID]:
    params = {"org": organization_id, "role": role.value}
    return list((await session.execute(_UNPURGED, params)).scalars())


async def set_purged(
    session: AsyncSession, organization_id: UUID, file_id: UUID, at: datetime | None
) -> None:
    await session.execute(_SET_PURGED, {"id": file_id, "org": organization_id, "at": at})
