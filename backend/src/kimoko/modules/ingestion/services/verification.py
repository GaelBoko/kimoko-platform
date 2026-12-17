"""Verification of a finished upload (E3.3c; API-09, SEC-05, SEC-07 to SEC-09, ADR 0021).

The browser wrote clear text to `working/{org}/uploads/{id}`. This service, run by `worker-ingest`
for `UploadCompleted`:

1. reads the object once: size, SHA-256, the first bytes (real type by magic bytes), and, for a
   container, a temporary copy to inspect its entries;
2. refuses what is wrong: announced hash false → `hash_mismatch`; type not allowed or not the
   announced one, unsafe ZIP → `rejected_type`; the transit object is deleted either way;
3. otherwise re-writes it **encrypted** (organisation DEK, STREAM segments) under a
   content-addressed key, records it in `file_object` (`encryption='org_dek'`), links the upload
   to it and moves it to `scanning` (the antivirus decides next, E3.4).

Idempotent: a job run again after its commit finds the upload settled; run again after a crash
between the write and the commit, it finds the encrypted object and records it.
"""

from __future__ import annotations

import contextlib
import hashlib
import stat
import tempfile
import zipfile
from typing import IO
from uuid import UUID

import magic
import structlog

from kimoko.core.db import UnitOfWork
from kimoko.modules.ingestion.domain.uploads import UploadPurpose
from kimoko.modules.ingestion.domain.verification import (
    Rejection,
    ZipEntry,
    container_check_needed,
    extension_for,
    inspect_zip,
    resolve_media_type,
)
from kimoko.modules.ingestion.repositories import uploads
from kimoko.modules.ingestion.repositories.uploads import UploadRecord
from kimoko.modules.storage.api import (
    Bucket,
    FileRole,
    FileService,
    ObjectExistsError,
    ObjectNotFoundError,
    ObjectStore,
    OrganizationKeys,
    ScanState,
    content_key,
    encrypt_stream,
    encrypted_size,
    object_context,
)

__all__ = ["UploadVerifier"]

_log = structlog.get_logger(__name__)

_HEAD_BYTES = 64 * 1024  # enough for libmagic to name PDF, images, audio, OOXML and ODF
_SPOOL = 8 * 1024 * 1024


class UploadVerifier:
    def __init__(self, store: ObjectStore, keys: OrganizationKeys) -> None:
        self._store = store
        self._keys = keys
        self._files = FileService(store)

    async def verify(self, uow: UnitOfWork, organization_id: UUID, upload_id: UUID) -> ScanState:
        upload = await uploads.get_for_worker(uow.session, organization_id, upload_id)
        if upload is None or upload.completed_at is None:
            raise LookupError("upload to verify not found")  # a defect: the job fails, visibly
        if upload.scan_state is not ScanState.PENDING:
            return upload.scan_state  # settled by an earlier run

        role = file_role_for(upload.purpose)
        target = _target_key(upload, role)
        observed = await self._observe(upload)
        if observed is None:
            # The transit object is gone: a run that wrote the encrypted object and lost its
            # commit (it was verified then, the key is content-addressed). Anything else is lost.
            if await self._store.head(Bucket.WORKING, target) is None:
                raise LookupError("upload object is gone")
            return await self._settle(uow, upload, target, upload.announced_media_type)

        if observed.sha256 != upload.announced_sha256 or observed.size != upload.announced_size:
            return await self._reject(uow, upload, ScanState.HASH_MISMATCH, "hash_mismatch")
        media_type = resolve_media_type(upload.purpose, upload.announced_media_type, observed.real)
        if isinstance(media_type, Rejection):
            return await self._reject(uow, upload, ScanState.REJECTED_TYPE, media_type.value)
        if observed.spooled is not None:
            try:
                verdict = _check_container(observed.spooled, media_type, upload.announced_size)
            finally:
                observed.spooled.close()
            if verdict is not None:
                return await self._reject(uow, upload, ScanState.REJECTED_TYPE, verdict.value)
        return await self._settle(uow, upload, target, media_type)

    # --- Steps -----------------------------------------------------------------------------

    async def _observe(self, upload: UploadRecord) -> _Observed | None:
        if await self._store.head(Bucket.WORKING, upload.working_key) is None:
            return None
        digest = hashlib.sha256()
        size = 0
        head = bytearray()
        spool: IO[bytes] | None = None
        # The container check needs the whole file; the announced type tells if it is one.
        if container_check_needed(upload.announced_media_type):
            spool = tempfile.SpooledTemporaryFile(max_size=_SPOOL)  # noqa: SIM115
        try:
            async for chunk in self._store.get_stream(Bucket.WORKING, upload.working_key):
                digest.update(chunk)
                size += len(chunk)
                if len(head) < _HEAD_BYTES:
                    head += chunk[: _HEAD_BYTES - len(head)]
                if spool is not None:
                    spool.write(chunk)
        except ObjectNotFoundError:
            if spool is not None:
                spool.close()
            return None
        except BaseException:
            if spool is not None:
                spool.close()
            raise
        real = magic.from_buffer(bytes(head), mime=True)
        return _Observed(digest.hexdigest(), size, real, spool)

    async def _settle(
        self, uow: UnitOfWork, upload: UploadRecord, target: str, media_type: str
    ) -> ScanState:
        """Encrypt under the content-addressed key, record, link, delete the transit object."""
        dek = await self._keys.dek(uow, upload.organization_id)
        stored = encrypted_size(upload.announced_size)
        await self._files.hold(uow, upload.organization_id, Bucket.WORKING, target)
        if await self._store.head(Bucket.WORKING, upload.working_key) is not None:
            with contextlib.suppress(ObjectExistsError):  # content-addressed: already stored
                await self._store.put_stream(
                    Bucket.WORKING,
                    target,
                    encrypt_stream(
                        dek,
                        self._store.get_stream(Bucket.WORKING, upload.working_key),
                        context=object_context(Bucket.WORKING, target),
                    ),
                )
        record = await self._files.record(
            uow,
            upload.organization_id,
            bucket=Bucket.WORKING,
            key=target,
            role=file_role_for(upload.purpose),
            media_type=media_type,
            size_bytes=stored,
            sha256=upload.announced_sha256,
            encryption="org_dek",
            created_by=upload.created_by,
        )
        await uploads.set_state(
            uow.session, upload.organization_id, upload.id, ScanState.SCANNING, file_id=record.id
        )
        await self._store.delete(
            Bucket.WORKING, upload.working_key
        )  # no plain text kept (ADR 0021)
        _log.info("upload_verified", upload_id=str(upload.id), media_type=media_type)
        return ScanState.SCANNING

    async def _reject(
        self, uow: UnitOfWork, upload: UploadRecord, state: ScanState, reason: str
    ) -> ScanState:
        await uploads.set_state(uow.session, upload.organization_id, upload.id, state)
        await self._store.delete(Bucket.WORKING, upload.working_key)
        _log.warning("upload_rejected", upload_id=str(upload.id), reason=reason)  # no content
        return state


class _Observed:
    __slots__ = ("real", "sha256", "size", "spooled")

    def __init__(self, sha256: str, size: int, real: str, spooled: IO[bytes] | None) -> None:
        self.sha256 = sha256
        self.size = size
        self.real = real
        self.spooled = spooled


def file_role_for(purpose: UploadPurpose) -> FileRole:
    return {
        UploadPurpose.BLOCK_FILE: FileRole.BLOCK_FILE,
        UploadPurpose.IMPORT: FileRole.IMPORT_ORIGINAL,
        UploadPurpose.CONSENT_PROOF: FileRole.CONSENT_PROOF,
    }[purpose]


def _target_key(upload: UploadRecord, role: FileRole) -> str:
    return content_key(
        upload.organization_id,
        role=role,
        sha256=upload.announced_sha256,
        extension=extension_for(upload.announced_media_type),
    )


def _check_container(spooled: IO[bytes], media_type: str, archive_size: int) -> Rejection | None:
    spooled.seek(0)
    try:
        with zipfile.ZipFile(spooled) as archive:
            entries = [
                ZipEntry(
                    name=info.filename,
                    size=info.file_size,
                    compressed_size=info.compress_size,
                    is_symlink=stat.S_ISLNK(info.external_attr >> 16),
                    is_encrypted=bool(info.flag_bits & 0x1),
                )
                for info in archive.infolist()
            ]
    except (zipfile.BadZipFile, OSError):
        return Rejection.ZIP_INVALID
    return inspect_zip(
        entries, archive_size=archive_size, images_only=media_type == "application/zip"
    )
