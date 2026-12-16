"""Recognised text of an archived page (E6.1; ARCHITECTURE.md §10, `ingestion.recognize_page`).

The page is read as sealed (`documents.read_sealed_content`). Two kinds of block have text without
any recognition engine: a `text` block (E6.1a) and the text layer of a `pdf` block (E6.1b). An
`image` block, and a `pdf` block with no text layer (a scan), are read by the OCR (E6.1c, ADR 0041):
the positions of the words go to a file `word_positions`, encrypted with the key of the
organisation, linked by `page_text.layout_file_id`. An `audio` block is transcribed the same way
(E6.1d, ADR 0042): the timings of the words go to the same kind of file. Each gets a current
`page_text` row, one journal entry and `PageTextUpdated`, in one transaction.
Nothing is written to the page, its blocks, its seal or the archive bucket: the text is a derived,
recomputable copy (H-20, INV-1). Running it again finds the runs already recorded and does nothing
(idempotent).

A PDF or an image is read from `archive`, decrypted with the key of the page and compared with its
recorded hash first: an object that changed is never indexed, it is reported as `FixityService` does
(journal and `FixityFailed`). Everything is read before anything is written, so that the lock of the
journal chain is not held while objects are read. A store or key service that cannot be reached
fails the job, which is retried; a PDF that cannot be read (scan, password, damage) gives no text
and does not stop the other blocks.

The journal and the event carry identifiers and the engine, never the text (INV-6, §10.5).
"""

from __future__ import annotations

import contextlib
import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from uuid import UUID

import structlog

from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.events import Outbox
from kimoko.core.ids import new_id
from kimoko.modules.documents.api import SealedBlock, read_sealed_content
from kimoko.modules.ingestion.domain import ocr, pdf_text, transcription
from kimoko.modules.ingestion.domain.native_text import (
    ENGINE,
    ENGINE_VERSION,
    NATIVE_QUALITY,
    native_text,
)
from kimoko.modules.ingestion.domain.ocr import OcrEngine, OcrError, OcrOutcome
from kimoko.modules.ingestion.domain.pdf_text import ExtractedPdf, PdfTextError, PdfTextExtractor
from kimoko.modules.ingestion.domain.transcription import (
    TranscriptionEngine,
    TranscriptionError,
    TranscriptionOutcome,
)
from kimoko.modules.ingestion.events import PageTextUpdated
from kimoko.modules.ingestion.repositories import page_text
from kimoko.modules.storage.api import (
    Bucket,
    FileRole,
    FileService,
    FixityOutcome,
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

__all__ = ["PageRecognition", "RecognitionUnavailableError"]

SYSTEM_ACTOR = "system:recognition"
_log = structlog.get_logger(__name__)


class RecognitionUnavailableError(RuntimeError):
    """The store or the key service could not be reached: the job fails and is retried."""


@dataclass(frozen=True, slots=True)
class _Found:
    block_id: UUID
    engine: str
    engine_version: str
    text: str
    quality: float | None
    truncated: bool = False
    layout: bytes | None = None  # the positions of the words, for a text read by OCR


@dataclass(slots=True)
class _Read:
    """What one run has read: each archive file once, whatever the number of blocks using it."""

    contents: dict[UUID, bytes | None] = field(default_factory=dict)
    extracted: dict[UUID, ExtractedPdf | None] = field(default_factory=dict)
    ocr: dict[UUID, OcrOutcome | None] = field(default_factory=dict)
    heard: dict[UUID, TranscriptionOutcome | None] = field(default_factory=dict)
    failed: list[FixityOutcome] = field(default_factory=list)


class PageRecognition:
    def __init__(
        self,
        audit: AuditLog | None = None,
        outbox: Outbox | None = None,
        *,
        store: ObjectStore | None = None,
        provider: KeyProvider | None = None,
        extractor: PdfTextExtractor | None = None,
        ocr_engine: OcrEngine | None = None,
        transcriber: TranscriptionEngine | None = None,
    ) -> None:
        self._audit = audit or AuditLog()
        self._outbox = outbox or Outbox()
        self._extractor = extractor
        self._ocr = ocr_engine
        self._transcriber = transcriber
        self._store = store
        self._fixity = (
            None
            if store is None or provider is None
            else FixityService(store, OrganizationKeys(provider))
        )
        self._org_keys = None if provider is None else OrganizationKeys(provider)
        self._page_keys = None if provider is None else PageKeys(provider)

    async def recognize(self, uow: UnitOfWork, organization_id: UUID, page_id: UUID) -> int:
        """Record the text the blocks of an archived page carry or show; the texts added."""
        content = await read_sealed_content(uow, organization_id, page_id)
        if content is None:  # not archived (a draft, or a page withdrawn since): nothing to read
            return 0
        actor = AuditActor.system_actor(SYSTEM_ACTOR)
        found: list[_Found] = []
        read = _Read()
        for block in content.blocks:
            if block.type == "text":
                if not await self._is_new(uow, organization_id, block.id, ENGINE, ENGINE_VERSION):
                    continue
                text = native_text(block.type, block.text_plain)
                if text is not None:
                    found.append(_Found(block.id, ENGINE, ENGINE_VERSION, text, NATIVE_QUALITY))
            elif block.type == "pdf" and block.file_id is not None:
                pdf = await self._pdf_block(uow, organization_id, page_id, block, read)
                if pdf is not None:
                    found.append(pdf)
            elif block.type == "image" and block.file_id is not None:
                image = await self._ocr_block(uow, organization_id, page_id, block, read, "image")
                if image is not None:
                    found.append(image)
            elif block.type == "audio" and block.file_id is not None:
                audio = await self._audio_block(uow, organization_id, page_id, block, read)
                if audio is not None:
                    found.append(audio)
        for result in read.failed:  # all read before the journal is locked
            await self._fixity_failed(uow, actor, organization_id, result)
        for item in found:
            await self._record(uow, actor, organization_id, page_id, item)
        return len(found)

    async def _is_new(
        self, uow: UnitOfWork, organization_id: UUID, block_id: UUID, engine: str, version: str
    ) -> bool:
        return not await page_text.run_exists(
            uow.session, organization_id, block_id, engine, version
        )

    async def _pdf_block(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        block: SealedBlock,
        read: _Read,
    ) -> _Found | None:
        """The text layer of a PDF; a PDF with none is a scan, which the OCR reads (ADR 0041)."""
        extractor = self._extractor
        if extractor is not None:
            version = pdf_text.engine_version(extractor.library_version)
            if not await self._is_new(uow, organization_id, block.id, pdf_text.ENGINE, version):
                return None  # its text layer is already recorded
            layer = await self._pdf_text(uow, organization_id, page_id, block, read)
            if layer is not None:
                return layer
        else:
            _log.warning("pdf_text_skipped", reason="no_extractor", block_id=str(block.id))
        return await self._ocr_block(uow, organization_id, page_id, block, read, "pdf")

    async def _pdf_text(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        block: SealedBlock,
        read: _Read,
    ) -> _Found | None:
        extractor, file_id = self._extractor, block.file_id
        if extractor is None or file_id is None:
            return None
        if file_id not in read.extracted:  # a file used by two blocks is read once
            read.extracted[file_id] = await self._extract(
                uow, organization_id, page_id, file_id, read
            )
        pdf = read.extracted[file_id]
        recognized = None if pdf is None else pdf_text.recognized(pdf.pages)
        if recognized is None:
            return None
        version = pdf_text.engine_version(extractor.library_version)
        return _Found(
            block.id, pdf_text.ENGINE, version, recognized.text, None, recognized.truncated
        )

    async def _extract(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        file_id: UUID,
        read: _Read,
    ) -> ExtractedPdf | None:
        assert self._extractor is not None
        content = await self._content(uow, organization_id, page_id, file_id, read)
        if content is None:
            return None
        try:
            return await self._extractor.extract(content, max_chars=pdf_text.MAX_TEXT_CHARS)
        except PdfTextError as error:  # a scan, a password, damage: no text, not a failure
            _log.warning("pdf_text_unreadable", code=error.code, file_id=str(file_id))
            return None

    async def _ocr_block(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        block: SealedBlock,
        read: _Read,
        kind: str,
    ) -> _Found | None:
        engine, file_id = self._ocr, block.file_id
        if engine is None or file_id is None:
            _log.warning("ocr_skipped", reason="no_engine", block_id=str(block.id))
            return None
        tool_version = await engine.version()
        version = ocr.engine_version(tool_version)
        if not await self._is_new(uow, organization_id, block.id, ocr.ENGINE, version):
            return None
        if file_id not in read.ocr:  # a file used by two blocks is read once
            read.ocr[file_id] = await self._read_scan(
                uow, organization_id, page_id, file_id, read, kind
            )
        outcome = read.ocr[file_id]
        if outcome is None:
            return None
        recognized = ocr.recognized(outcome.pages, tool_version)
        if recognized is None:
            return None
        return _Found(
            block.id,
            ocr.ENGINE,
            version,
            recognized.text,
            recognized.quality,
            truncated=recognized.truncated or outcome.page_count > len(outcome.pages),
            layout=recognized.positions,
        )

    async def _read_scan(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        file_id: UUID,
        read: _Read,
        kind: str,
    ) -> OcrOutcome | None:
        assert self._ocr is not None
        content = await self._content(uow, organization_id, page_id, file_id, read)
        if content is None:
            return None
        try:
            if kind == "pdf":
                return await self._ocr.recognize_pdf(
                    content, max_pages=ocr.MAX_PAGES, max_pixels=ocr.MAX_PIXELS
                )
            return await self._ocr.recognize_image(content, max_pixels=ocr.MAX_PIXELS)
        except OcrError as error:  # too large, damaged, too slow: no text, not a failure
            _log.warning("ocr_unreadable", code=error.code, file_id=str(file_id))
            return None

    async def _audio_block(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        block: SealedBlock,
        read: _Read,
    ) -> _Found | None:
        """The words of a recording, with their timings (E6.1d, ADR 0042)."""
        engine, file_id = self._transcriber, block.file_id
        if engine is None or file_id is None:
            _log.warning("transcription_skipped", reason="no_engine", block_id=str(block.id))
            return None
        tool_version = await engine.version()
        name = transcription.engine_name(engine.model)
        version = transcription.engine_version(tool_version)
        if not await self._is_new(uow, organization_id, block.id, name, version):
            return None
        if file_id not in read.heard:  # a file used by two blocks is heard once
            read.heard[file_id] = await self._hear(uow, organization_id, page_id, file_id, read)
        outcome = read.heard[file_id]
        if outcome is None:
            return None
        speech = transcription.recognized(outcome, model=engine.model, tool_version=tool_version)
        if speech is None:
            return None
        return _Found(
            block.id,
            name,
            version,
            speech.text,
            speech.quality,
            truncated=speech.truncated,
            layout=speech.positions,
        )

    async def _hear(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        file_id: UUID,
        read: _Read,
    ) -> TranscriptionOutcome | None:
        assert self._transcriber is not None
        content = await self._content(uow, organization_id, page_id, file_id, read)
        if content is None:
            return None
        try:
            return await self._transcriber.transcribe(
                content, max_seconds=transcription.MAX_DURATION_SECONDS
            )
        except TranscriptionError as error:  # damaged, too slow: no text, not a failure
            _log.warning("transcription_unreadable", code=error.code, file_id=str(file_id))
            return None

    async def _content(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        file_id: UUID,
        read: _Read,
    ) -> bytes | None:
        """The clear content of an archive file, read once; `None` if it is not what was sealed
        (altered, missing): it is reported and never indexed."""
        if file_id in read.contents:
            return read.contents[file_id]
        fixity, keys = self._fixity, self._page_keys
        if fixity is None or keys is None:
            return None
        page_keys = keys

        async def page_key() -> bytes:
            return await page_keys.dek(uow, organization_id, page_id)

        result = await fixity.examine(
            uow, organization_id, file_id, data_key=page_key, keep_content=True
        )
        if result.outcome == "error":
            raise RecognitionUnavailableError(f"cannot read file {file_id}")
        content = result.content if result.ok else None
        if content is None:
            read.failed.append(result)  # altered, missing or unreadable: never indexed
        read.contents[file_id] = content
        return content

    async def _fixity_failed(
        self, uow: UnitOfWork, actor: AuditActor, organization_id: UUID, result: FixityOutcome
    ) -> None:
        assert self._fixity is not None
        await self._fixity.record(uow, actor, organization_id, result)

    async def _record(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        organization_id: UUID,
        page_id: UUID,
        item: _Found,
    ) -> None:
        text_id = new_id()
        layout_file_id = (
            None
            if item.layout is None
            else await self._store_layout(uow, organization_id, page_id, item.layout)
        )
        await page_text.insert_current(
            uow.session,
            organization_id,
            text_id=text_id,
            page_id=page_id,
            block_id=item.block_id,
            engine=item.engine,
            engine_version=item.engine_version,
            plain_text=item.text,
            quality_score=item.quality,
            layout_file_id=layout_file_id,
        )
        details: dict[str, str | bool] = {
            "page_id": str(page_id),
            "block_id": str(item.block_id),
            "engine": item.engine,
            "engine_version": item.engine_version,
        }
        if item.truncated:
            details["truncated"] = True
        await self._audit.append(
            uow, actor, AuditOperation.PAGE_TEXT_RECORDED, "page_text", text_id, details
        )
        await self._outbox.add(
            uow,
            actor,
            PageTextUpdated(
                page_id=page_id,
                block_id=item.block_id,
                engine=item.engine,
                engine_version=item.engine_version,
            ),
        )

    async def _store_layout(
        self, uow: UnitOfWork, organization_id: UUID, page_id: UUID, positions: bytes
    ) -> UUID:
        """The positions of the words: a derivative, encrypted with the key of the organisation
        (not the one of the page: it is not sealed and must outlive a cryptographic erasure of the
        page, H-20), under a content-addressed key, so that a retry finds it again."""
        store, keys = self._store, self._org_keys
        assert store is not None
        assert keys is not None
        sha256 = hashlib.sha256(positions).hexdigest()
        key = content_key(
            organization_id, page_id, role=FileRole.WORD_POSITIONS, sha256=sha256, extension="json"
        )
        files = FileService(store)
        await files.hold(uow, organization_id, Bucket.DERIVATIVES, key)
        dek = await keys.dek(uow, organization_id)
        with contextlib.suppress(ObjectExistsError):  # content-addressed: already stored
            await store.put_stream(
                Bucket.DERIVATIVES,
                key,
                encrypt_stream(
                    dek, _chunks(positions), context=object_context(Bucket.DERIVATIVES, key)
                ),
                content_type="application/octet-stream",
            )
        record = await files.record(
            uow,
            organization_id,
            bucket=Bucket.DERIVATIVES,
            key=key,
            role=FileRole.WORD_POSITIONS,
            media_type="application/json",
            size_bytes=encrypted_size(len(positions)),
            sha256=sha256,
            encryption="org_dek",
            created_by=None,
        )
        if record.scan_state is not ScanState.CLEAN:
            # Made here from a file scanned before it was archived: nothing to scan.
            await files.set_scan_state(uow, organization_id, record.id, ScanState.CLEAN)
        return record.id


async def _chunks(data: bytes) -> AsyncIterator[bytes]:
    yield data
