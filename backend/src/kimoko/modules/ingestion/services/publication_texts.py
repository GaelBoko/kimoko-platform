"""The recognised text of pages, for the checks of a publication (E10.3c1), and the positions of
its words, for the public copy (E11.3b3, ADR 0072).

`page_text` belongs to `ingestion`. The text is read for a check (quality, personal data) and is
never stored or logged by the caller (DB-17). The caller read the document and holds the right to
publish it (INV-4); RLS isolates the organisations (INV-5)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.modules.ingestion.repositories import page_text
from kimoko.modules.storage.api import (
    KeyProvider,
    ObjectStore,
    OrganizationKeys,
    decrypt_stream,
    file_records,
    object_context,
)

__all__ = ["RecognizedText", "WordPositionsError", "read_recognized_texts", "read_word_positions"]

# A positions file is a few hundred kilobytes; a bigger one is not read into memory.
WORD_POSITIONS_MAX_BYTES: Final = 20 * 1024 * 1024
_ORG_DEK: Final = "org_dek"  # as `recognition._store_layout` writes it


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


class WordPositionsError(Exception):
    """A positions file cannot be read: `too_large`, `mismatch` (its clear hash) or `invalid`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def read_word_positions(
    uow: UnitOfWork,
    store: ObjectStore,
    provider: KeyProvider,
    organization_id: UUID,
    page_ids: Sequence[UUID],
) -> dict[UUID, Mapping[str, object]]:
    """The current word positions of the blocks of `page_ids`, by block: the derivative linked by
    `page_text.layout_file_id`, decrypted with the key of the organisation and checked against its
    clear hash. Outside the seal (H-20): the seal verification does not read it. For the publisher,
    which filters it before anything goes public (ADR 0068)."""
    rows = await page_text.current_of_pages(uow.session, organization_id, page_ids)
    layouts = {
        current.block_id: current.layout_file_id
        for _, current in rows
        if current.layout_file_id is not None
    }
    if not layouts:
        return {}
    records = await file_records(uow, organization_id, list(layouts.values()))
    dek = await OrganizationKeys(provider).dek(uow, organization_id, create=False)
    found: dict[UUID, Mapping[str, object]] = {}
    for block_id, file_id in layouts.items():
        record = records[file_id]
        if record.encryption != _ORG_DEK:
            raise WordPositionsError("invalid")
        if record.size_bytes > WORD_POSITIONS_MAX_BYTES:
            raise WordPositionsError("too_large")
        content = b"".join(
            [
                chunk
                async for chunk in decrypt_stream(
                    dek,
                    store.get_stream(record.bucket, record.object_key),
                    context=object_context(record.bucket, record.object_key),
                )
            ]
        )
        if hashlib.sha256(content).hexdigest() != record.sha256:
            raise WordPositionsError("mismatch")
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise WordPositionsError("invalid")
        found[block_id] = parsed
    return found
