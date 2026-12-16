"""Recognised text of an archived page (E6.1; ARCHITECTURE.md §10, `ingestion.recognize_page`).

The page is read as sealed (`documents.read_sealed_content`). Two kinds of block have text without
any recognition engine: a `text` block (E6.1a) and the text layer of a `pdf` block (E6.1b). Each
gets a current `page_text` row, one journal entry and `PageTextUpdated`, in one transaction.
Nothing is written to the page, its blocks, its seal or the archive bucket: the text is a derived,
recomputable copy (H-20, INV-1). Running it again finds the runs already recorded and does nothing
(idempotent).

A PDF is read from `archive`, decrypted with the key of the page and compared with its recorded
hash first: an object that changed is never indexed, it is reported as `FixityService` does
(journal and `FixityFailed`). Everything is read before anything is written, so that the lock of the
journal chain is not held while objects are read. A store or key service that cannot be reached
fails the job, which is retried; a PDF that cannot be read (scan, password, damage) gives no text
and does not stop the other blocks.

The journal and the event carry identifiers and the engine, never the text (INV-6, §10.5).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import structlog

from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.events import Outbox
from kimoko.core.ids import new_id
from kimoko.modules.documents.api import SealedBlock, read_sealed_content
from kimoko.modules.ingestion.domain import pdf_text
from kimoko.modules.ingestion.domain.native_text import (
    ENGINE,
    ENGINE_VERSION,
    NATIVE_QUALITY,
    native_text,
)
from kimoko.modules.ingestion.domain.pdf_text import ExtractedPdf, PdfTextError, PdfTextExtractor
from kimoko.modules.ingestion.events import PageTextUpdated
from kimoko.modules.ingestion.repositories import page_text
from kimoko.modules.storage.api import (
    FixityOutcome,
    FixityService,
    KeyProvider,
    ObjectStore,
    OrganizationKeys,
    PageKeys,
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


class PageRecognition:
    def __init__(
        self,
        audit: AuditLog | None = None,
        outbox: Outbox | None = None,
        *,
        store: ObjectStore | None = None,
        provider: KeyProvider | None = None,
        extractor: PdfTextExtractor | None = None,
    ) -> None:
        self._audit = audit or AuditLog()
        self._outbox = outbox or Outbox()
        self._extractor = extractor
        self._fixity = (
            None
            if store is None or provider is None
            else FixityService(store, OrganizationKeys(provider))
        )
        self._page_keys = None if provider is None else PageKeys(provider)

    async def recognize(self, uow: UnitOfWork, organization_id: UUID, page_id: UUID) -> int:
        """Record the text the blocks of an archived page already carry; the texts added."""
        content = await read_sealed_content(uow, organization_id, page_id)
        if content is None:  # not archived (a draft, or a page withdrawn since): nothing to read
            return 0
        actor = AuditActor.system_actor(SYSTEM_ACTOR)
        found: list[_Found] = []
        failed: list[FixityOutcome] = []
        extracted: dict[UUID, ExtractedPdf | None] = {}
        for block in content.blocks:
            if block.type == "text":
                if not await self._is_new(uow, organization_id, block.id, ENGINE, ENGINE_VERSION):
                    continue
                text = native_text(block.type, block.text_plain)
                if text is not None:
                    found.append(_Found(block.id, ENGINE, ENGINE_VERSION, text, NATIVE_QUALITY))
            elif block.type == "pdf" and block.file_id is not None:
                pdf = await self._pdf_text(uow, organization_id, page_id, block, extracted, failed)
                if pdf is not None:
                    found.append(pdf)
        for result in failed:  # all read before the journal is locked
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

    async def _pdf_text(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        block: SealedBlock,
        extracted: dict[UUID, ExtractedPdf | None],
        failed: list[FixityOutcome],
    ) -> _Found | None:
        extractor, fixity, keys = self._extractor, self._fixity, self._page_keys
        file_id = block.file_id
        if extractor is None or fixity is None or keys is None or file_id is None:
            _log.warning("pdf_text_skipped", reason="no_extractor", block_id=str(block.id))
            return None
        version = pdf_text.engine_version(extractor.library_version)
        if not await self._is_new(uow, organization_id, block.id, pdf_text.ENGINE, version):
            return None
        if file_id not in extracted:  # a file used by two blocks is read once
            extracted[file_id] = await self._read_pdf(
                uow, organization_id, page_id, file_id, failed
            )
        pdf = extracted[file_id]
        recognized = None if pdf is None else pdf_text.recognized(pdf.pages)
        if recognized is None:
            return None
        return _Found(
            block.id, pdf_text.ENGINE, version, recognized.text, None, recognized.truncated
        )

    async def _read_pdf(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        file_id: UUID,
        failed: list[FixityOutcome],
    ) -> ExtractedPdf | None:
        assert self._fixity is not None
        assert self._page_keys is not None
        assert self._extractor is not None
        page_keys = self._page_keys

        async def page_key() -> bytes:
            return await page_keys.dek(uow, organization_id, page_id)

        result = await self._fixity.examine(
            uow, organization_id, file_id, data_key=page_key, keep_content=True
        )
        if result.outcome == "error":
            raise RecognitionUnavailableError(f"cannot read file {file_id}")
        if not result.ok or result.content is None:
            failed.append(result)  # altered, missing or unreadable: never indexed
            return None
        try:
            return await self._extractor.extract(result.content, max_chars=pdf_text.MAX_TEXT_CHARS)
        except PdfTextError as error:  # a scan, a password, damage: no text, not a failure
            _log.warning("pdf_text_unreadable", code=error.code, file_id=str(file_id))
            return None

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
