"""Recognised text of an archived page (E6.1a; ARCHITECTURE.md §10, `ingestion.recognize_page`).

The page is read as sealed (`documents.read_sealed_content`); each block with text of its own gets
a current `page_text` row, one journal entry and `PageTextUpdated`, in one transaction. Nothing is
written to the page, its blocks, its seal or the archive bucket: the text is a derived, recomputable
copy (H-20, INV-1). Running it again finds the runs already recorded and does nothing (idempotent).

The journal and the event carry identifiers and the engine, never the text (INV-6, §10.5).
"""

from __future__ import annotations

from uuid import UUID

from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.events import Outbox
from kimoko.core.ids import new_id
from kimoko.modules.documents.api import read_sealed_content
from kimoko.modules.ingestion.domain.native_text import (
    ENGINE,
    ENGINE_VERSION,
    NATIVE_QUALITY,
    native_text,
)
from kimoko.modules.ingestion.events import PageTextUpdated
from kimoko.modules.ingestion.repositories import page_text

__all__ = ["PageRecognition"]

SYSTEM_ACTOR = "system:recognition"


class PageRecognition:
    def __init__(self, audit: AuditLog | None = None, outbox: Outbox | None = None) -> None:
        self._audit = audit or AuditLog()
        self._outbox = outbox or Outbox()

    async def recognize(self, uow: UnitOfWork, organization_id: UUID, page_id: UUID) -> int:
        """Record the native text of the blocks of an archived page; the number of texts added."""
        content = await read_sealed_content(uow, organization_id, page_id)
        if content is None:  # not archived (a draft, or a page withdrawn since): nothing to read
            return 0
        actor = AuditActor.system_actor(SYSTEM_ACTOR)
        added = 0
        for block in content.blocks:
            found = native_text(block.type, block.text_plain)
            if found is None:
                continue
            if await page_text.run_exists(
                uow.session, organization_id, block.id, ENGINE, ENGINE_VERSION
            ):
                continue
            text_id = new_id()
            await page_text.insert_current(
                uow.session,
                organization_id,
                text_id=text_id,
                page_id=page_id,
                block_id=block.id,
                engine=ENGINE,
                engine_version=ENGINE_VERSION,
                plain_text=found,
                quality_score=NATIVE_QUALITY,
            )
            await self._audit.append(
                uow,
                actor,
                AuditOperation.PAGE_TEXT_RECORDED,
                "page_text",
                text_id,
                {
                    "page_id": str(page_id),
                    "block_id": str(block.id),
                    "engine": ENGINE,
                    "engine_version": ENGINE_VERSION,
                },
            )
            await self._outbox.add(
                uow,
                actor,
                PageTextUpdated(
                    page_id=page_id,
                    block_id=block.id,
                    engine=ENGINE,
                    engine_version=ENGINE_VERSION,
                ),
            )
            added += 1
        return added
