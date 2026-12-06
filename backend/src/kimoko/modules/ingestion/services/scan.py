"""Antivirus scan of a verified upload (E3.4; SECURITY_MODEL §12.1, INV-11).

The stored object is encrypted: it is decrypted as a stream and handed to clamd, nothing touches
the disk. `clean` is the only success. An infected file is deleted from `working`, its record and
the upload say `infected`. A scanner that fails raises: the job runs again, the file stays
`scanning` and unreadable by any other service until a verdict exists.
"""

from __future__ import annotations

from uuid import UUID

import structlog

from kimoko.core.db import UnitOfWork
from kimoko.modules.ingestion.domain.antivirus import VirusScanner
from kimoko.modules.ingestion.repositories import uploads
from kimoko.modules.storage.api import (
    FileService,
    ObjectStore,
    OrganizationKeys,
    ScanState,
    decrypt_stream,
    object_context,
)

__all__ = ["UploadScanner"]

_log = structlog.get_logger(__name__)


class UploadScanner:
    def __init__(self, store: ObjectStore, keys: OrganizationKeys, scanner: VirusScanner) -> None:
        self._store = store
        self._keys = keys
        self._scanner = scanner
        self._files = FileService(store)

    async def scan(self, uow: UnitOfWork, organization_id: UUID, upload_id: UUID) -> ScanState:
        upload = await uploads.get_for_worker(uow.session, organization_id, upload_id)
        if upload is None or upload.file_id is None:
            raise LookupError("verified upload not found")  # a defect: the job fails, visibly
        if upload.scan_state is not ScanState.SCANNING:
            return upload.scan_state  # settled by an earlier run
        file = await self._files.get(uow, organization_id, upload.file_id)
        dek = await self._keys.dek(uow, organization_id)
        clear = decrypt_stream(
            dek,
            self._store.get_stream(file.bucket, file.object_key),
            context=object_context(file.bucket, file.object_key),
        )
        result = await self._scanner.scan(clear)
        state = ScanState.INFECTED if result.infected else ScanState.CLEAN
        await self._files.set_scan_state(uow, organization_id, file.id, state)
        await uploads.set_state(uow.session, organization_id, upload.id, state, file_id=file.id)
        if result.infected:
            await self._store.delete(file.bucket, file.object_key)
            _log.warning("upload_infected", upload_id=str(upload.id), signature=result.signature)
        else:
            _log.info("upload_clean", upload_id=str(upload.id))
        return state
