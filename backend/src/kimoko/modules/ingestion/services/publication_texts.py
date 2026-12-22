"""The recognised text of pages, for the checks of a publication (E10.3c1).

`page_text` belongs to `ingestion`. The text is read for a check (quality, personal data) and is
never stored or logged by the caller (DB-17). The caller read the document and holds the right to
publish it (INV-4); RLS isolates the organisations (INV-5)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.modules.ingestion.repositories import page_text

__all__ = ["RecognizedText", "read_recognized_texts"]


@dataclass(frozen=True, slots=True)
class RecognizedText:
    page_id: UUID
    block_id: UUID
    plain_text: str
    quality_score: float | None  # None for a text layer or a text that was typed


async def read_recognized_texts(
    uow: UnitOfWork, organization_id: UUID, page_ids: Sequence[UUID]
) -> list[RecognizedText]:
    rows = await page_text.current_of_pages(uow.session, organization_id, page_ids)
    return [
        RecognizedText(page_id, current.block_id, current.plain_text, current.quality_score)
        for page_id, current in rows
    ]
