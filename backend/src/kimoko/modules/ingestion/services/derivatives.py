"""Thumbnails and light copies of an archived page (E6.3a, E6.3b; ADR 0043, 0044).

The page is read as sealed (`documents.read_sealed_content`), each image, PDF or audio file is
read from `archive` through `SealedReader` (decrypted with the key of the page, hash checked: an
altered object is never reduced, it is reported as `FixityService` does), and reduced by a
`DerivativeMaker` (images, PDF) or an `AudioReducer` (Opus), each in a process of its own. Each
derivative is a file of the bucket `derivatives`, encrypted with the key of the organisation (it is
not sealed and outlives a cryptographic erasure of the page, H-20), under a content-addressed key,
linked to its block by `block_derivative`, with one journal entry.

Nothing is written to the page, its blocks, its seal or the archive bucket (INV-1). Running it again
finds the thumbnail recorded and does nothing (idempotent). A file that cannot be read gives no
derivative and does not stop the other blocks; a store or key service that cannot be reached fails
the job, which is retried. The journal carries identifiers, the kind and the engine (INV-6).
"""

from __future__ import annotations

import contextlib
import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

import structlog

from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.ids import new_id
from kimoko.modules.documents.api import SealedBlock, read_sealed_content
from kimoko.modules.ingestion.domain import derivatives
from kimoko.modules.ingestion.domain.derivatives import (
    AudioReducer,
    Derivative,
    DerivativeError,
    DerivativeMaker,
)
from kimoko.modules.ingestion.repositories import block_derivative
from kimoko.modules.ingestion.services.sealed_reader import SealedReader
from kimoko.modules.storage.api import (
    Bucket,
    FileRole,
    FileService,
    FixityService,
    KeyProvider,
    ObjectExistsError,
    ObjectStore,
    OrganizationKeys,
    PageKeys,
    ScanState,
    content_key,
    encrypt_stream,
    encrypted_size,
    object_context,
)

__all__ = ["PageDerivatives"]

SYSTEM_ACTOR = "system:derivatives"
_log = structlog.get_logger(__name__)
_ROLES = {
    derivatives.DerivativeKind.THUMBNAIL: FileRole.THUMBNAIL,
    derivatives.DerivativeKind.LIGHT_COPY: FileRole.LIGHT_COPY,
}


@dataclass(frozen=True, slots=True)
class _Made:
    block_id: UUID
    derivative: Derivative
    engine: str
    engine_version: str
    source_sha256: str


class PageDerivatives:
    def __init__(
        self,
        maker: DerivativeMaker,
        *,
        store: ObjectStore,
        provider: KeyProvider,
        audio: AudioReducer | None = None,
        audit: AuditLog | None = None,
    ) -> None:
        self._maker = maker
        self._audio = audio
        self._store = store
        self._audit = audit or AuditLog()
        self._fixity = FixityService(store, OrganizationKeys(provider))
        self._org_keys = OrganizationKeys(provider)
        self._page_keys = PageKeys(provider)

    async def make(self, uow: UnitOfWork, organization_id: UUID, page_id: UUID) -> int:
        """Record the thumbnails and light copies of the blocks of an archived page; the number
        of derivatives added."""
        content = await read_sealed_content(uow, organization_id, page_id)
        if content is None:  # not archived (a draft, or a page withdrawn since): nothing to read
            return 0
        pillow, pdfium = await self._maker.library_versions()
        opus: str | None = None  # asked of ffmpeg only if the page has a recording
        reader = SealedReader(self._fixity, self._page_keys)
        reduced: dict[UUID, tuple[Derivative, ...] | None] = {}  # a file used twice: made once
        made: list[_Made] = []
        for block in content.blocks:
            if block.file_id is None or block.type not in ("image", "pdf", "audio"):
                continue
            if block.type == "audio":
                if self._audio is None:
                    continue
                if opus is None:
                    opus = await self._audio.version()
                engine, version = derivatives.ENGINE_AUDIO, opus
                kind = derivatives.DerivativeKind.LIGHT_COPY.value
            else:
                engine, version = (
                    (derivatives.ENGINE_IMAGE, derivatives.engine_version(pillow))
                    if block.type == "image"
                    else (derivatives.ENGINE_PDF, derivatives.engine_version(pdfium))
                )
                kind = derivatives.DerivativeKind.THUMBNAIL.value
            if await block_derivative.run_exists(
                uow.session, organization_id, block.id, kind, engine, version
            ):
                continue  # its derivatives are already recorded
            data = await reader.content(uow, organization_id, page_id, block.file_id)
            if data is None:
                continue
            if block.file_id not in reduced:
                reduced[block.file_id] = await self._reduce(block, data)
            sha256 = hashlib.sha256(data).hexdigest()
            for derivative in reduced[block.file_id] or ():
                made.append(_Made(block.id, derivative, engine, version, sha256))
        actor = AuditActor.system_actor(SYSTEM_ACTOR)
        for result in reader.failed:  # all read before the journal is locked
            await self._fixity.record(uow, actor, organization_id, result)
        for item in made:
            await self._record(uow, actor, organization_id, page_id, item)
        return len(made)

    async def _reduce(self, block: SealedBlock, data: bytes) -> tuple[Derivative, ...] | None:
        try:
            if block.type == "image":
                return await self._maker.from_image(data, max_pixels=derivatives.MAX_PIXELS)
            if block.type == "audio":
                assert self._audio is not None  # only asked for when there is an encoder
                light = await self._audio.from_audio(data)
                kept = derivatives.keeps_light_audio(len(data), len(light.data))
                return (light,) if kept else ()  # a "light" copy that is not lighter is not kept
            return await self._maker.from_pdf(data, max_pixels=derivatives.MAX_PIXELS)
        except DerivativeError as error:  # too large, damaged, too slow: none, not a failure
            _log.warning("derivative_unreadable", code=error.code, block_id=str(block.id))
            return None

    async def _record(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        organization_id: UUID,
        page_id: UUID,
        item: _Made,
    ) -> None:
        kind = item.derivative.kind
        file_id = await self._store_file(uow, organization_id, page_id, item.derivative)
        derivative_id = new_id()
        await block_derivative.insert(
            uow.session,
            organization_id,
            derivative_id=derivative_id,
            page_id=page_id,
            block_id=item.block_id,
            kind=kind.value,
            file_id=file_id,
            source_sha256=item.source_sha256,
            engine=item.engine,
            engine_version=item.engine_version,
        )
        await self._audit.append(
            uow,
            actor,
            AuditOperation.PAGE_DERIVATIVE_RECORDED,
            "block_derivative",
            derivative_id,
            {
                "page_id": str(page_id),
                "block_id": str(item.block_id),
                "kind": kind.value,
                "engine": item.engine,
                "engine_version": item.engine_version,
            },
        )

    async def _store_file(
        self, uow: UnitOfWork, organization_id: UUID, page_id: UUID, item: Derivative
    ) -> UUID:
        """A derivative: encrypted with the key of the organisation, under a content-addressed key
        (a retry finds it again), declared `clean` (made here from a file already scanned)."""
        data = item.data
        sha256 = hashlib.sha256(data).hexdigest()
        role = _ROLES[item.kind]
        key = content_key(
            organization_id, page_id, role=role, sha256=sha256, extension=item.extension
        )
        files = FileService(self._store)
        await files.hold(uow, organization_id, Bucket.DERIVATIVES, key)
        dek = await self._org_keys.dek(uow, organization_id)
        with contextlib.suppress(ObjectExistsError):  # content-addressed: already stored
            await self._store.put_stream(
                Bucket.DERIVATIVES,
                key,
                encrypt_stream(dek, _chunks(data), context=object_context(Bucket.DERIVATIVES, key)),
                content_type="application/octet-stream",
            )
        record = await files.record(
            uow,
            organization_id,
            bucket=Bucket.DERIVATIVES,
            key=key,
            role=role,
            media_type=item.media_type,
            size_bytes=encrypted_size(len(data)),
            sha256=sha256,
            encryption="org_dek",
            created_by=None,
        )
        if record.scan_state is not ScanState.CLEAN:
            await files.set_scan_state(uow, organization_id, record.id, ScanState.CLEAN)
        return record.id


async def _chunks(data: bytes) -> AsyncIterator[bytes]:
    yield data
