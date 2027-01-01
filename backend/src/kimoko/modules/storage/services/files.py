"""Recording a stored file (E3.1b; R4: a record exists only for an object that physically exists).

The caller wrote the object (upload verification E3.3, archiving E5); this service checks it is
there with the announced size, then records it. The same content under the same key is recorded
once and returned again (content-addressed, idempotent). The record never leaves `pending` here:
the scan decides (E3.4).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from uuid import UUID

from kimoko.core import clock
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.ids import new_id
from kimoko.modules.storage.domain.keys import (
    Bucket,
    FileRole,
    ScanState,
    is_sha256,
    is_valid_key,
)
from kimoko.modules.storage.domain.object_store import ObjectStore
from kimoko.modules.storage.repositories import files
from kimoko.modules.storage.repositories.files import FileRecord

__all__ = ["FileService", "file_records", "hold_file"]

_ENCRYPTIONS = frozenset({"org_dek", "page_dek", "none"})


class FileService:
    def __init__(self, store: ObjectStore) -> None:
        self._store = store

    async def record(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        *,
        bucket: Bucket,
        key: str,
        role: FileRole,
        media_type: str,
        size_bytes: int,
        sha256: str,
        encryption: str,
        created_by: UUID | None,
    ) -> FileRecord:
        if not is_valid_key(key) or not is_sha256(sha256) or encryption not in _ENCRYPTIONS:
            raise ValueError("invalid file record")
        stored = await self._store.head(bucket, key)
        if stored is None or stored.size_bytes != size_bytes:
            raise KimokoError(ErrorCode.UPLOAD_INCOMPLETE)
        session = uow.session
        await files.insert(
            session,
            file_id=new_id(),
            organization_id=organization_id,
            bucket=bucket,
            key=key,
            role=role,
            media_type=media_type,
            size_bytes=size_bytes,
            sha256=sha256,
            encryption=encryption,
            created_by=created_by,
        )
        record = await files.by_key(session, organization_id, bucket, key)
        if record is None:  # RLS hides it: the scope is not this organisation's
            raise KimokoError(ErrorCode.NOT_FOUND)
        if record.sha256 != sha256 or record.size_bytes != size_bytes:
            # A content-addressed key can only name its own content: the store is inconsistent.
            raise KimokoError(ErrorCode.UPLOAD_HASH_MISMATCH)
        if record.purged_at is not None:  # the same content is stored again (ADR 0038)
            await files.set_purged(session, organization_id, record.id, None)
            record = replace(record, purged_at=None)
        return record

    async def hold(self, uow: UnitOfWork, organization_id: UUID, bucket: Bucket, key: str) -> None:
        """Before writing an object that may already be recorded: lock its record, so that the
        purge cannot remove the object between the write and `record` (ADR 0038)."""
        await files.lock_key(uow.session, organization_id, bucket, key)

    async def get(self, uow: UnitOfWork, organization_id: UUID, file_id: UUID) -> FileRecord:
        record = await files.by_id(uow.session, organization_id, file_id)
        if record is None:
            raise KimokoError(ErrorCode.NOT_FOUND)
        return record

    async def find(
        self, uow: UnitOfWork, organization_id: UUID, bucket: Bucket, key: str
    ) -> FileRecord | None:
        """The record of the object stored under `key`, if one references it."""
        return await files.by_key(uow.session, organization_id, bucket, key)

    async def unpurged(self, uow: UnitOfWork, organization_id: UUID, role: FileRole) -> list[UUID]:
        """The files of `working` of this role whose object was not removed yet."""
        return await files.unpurged_ids(uow.session, organization_id, role)

    async def mark_purged(self, uow: UnitOfWork, organization_id: UUID, file_id: UUID) -> None:
        """The caller removed the object from `working`; the record stays (ADR 0038)."""
        await files.set_purged(uow.session, organization_id, file_id, clock.now())

    async def set_scan_state(
        self, uow: UnitOfWork, organization_id: UUID, file_id: UUID, state: ScanState
    ) -> None:
        """The scan's verdict (E3.4); the database refuses to leave a final state."""
        await files.set_scan_state(uow.session, organization_id, file_id, state)


async def file_records(
    uow: UnitOfWork, organization_id: UUID, file_ids: Sequence[UUID]
) -> dict[UUID, FileRecord]:
    """The records of the organisation among `file_ids`, by id. The caller checked the rights."""
    if not file_ids:
        return {}
    found = await files.by_ids(uow.session, organization_id, file_ids)
    return {record.id: record for record in found}


async def hold_file(uow: UnitOfWork, organization_id: UUID, file_id: UUID) -> FileRecord | None:
    """The file about to be attached, locked until the end of the transaction so that it is not
    purged meanwhile; `None` if unknown or already purged (ADR 0038)."""
    record = await files.share(uow.session, organization_id, file_id)
    return None if record is None or record.purged_at is not None else record
