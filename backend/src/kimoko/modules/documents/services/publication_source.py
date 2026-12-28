"""The documents side of a publication (E11.3b1, ADR 0072): what the publisher reads to make the
public copy of the pages a scope covers.

No rights check: the publisher calls it as the system actor, in a `UnitOfWork` scoped to the
organisation of the request, after a campaign let the request through (INV-11); RLS isolates the
organisations (INV-5). The recognised text stays in `ingestion` (`read_recognized_texts`) and the
typed text in `read_block_texts`."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.modules.documents.repositories.publication_source import (
    SourceBlock,
    SourceDocument,
    SourcePage,
    blocks_left_unsourced,
    source_blocks,
    source_document,
    source_pages,
)

__all__ = [
    "PublicationSource",
    "SourceBlock",
    "SourceDocument",
    "SourcePage",
    "SourcePageWithBlocks",
    "read_blocks_left_unsourced",
    "read_publication_source",
]


@dataclass(frozen=True, slots=True)
class SourcePageWithBlocks:
    page: SourcePage
    blocks: tuple[SourceBlock, ...]  # by position


@dataclass(frozen=True, slots=True)
class PublicationSource:
    document: SourceDocument
    pages: tuple[SourcePageWithBlocks, ...]  # in the order of the `page_ids` asked


async def read_publication_source(
    uow: UnitOfWork, organization_id: UUID, document_id: UUID, page_ids: Sequence[UUID]
) -> PublicationSource | None:
    """The document and the pages among `page_ids` that belong to it, in that order; a page
    missing or of another document is left out (the caller decides). None without the document
    (unknown, or of another organisation: RLS)."""
    document = await source_document(uow.session, organization_id, document_id)
    if document is None:
        return None
    pages = {
        p.id: p for p in await source_pages(uow.session, organization_id, document_id, page_ids)
    }
    blocks: dict[UUID, list[SourceBlock]] = {}
    for block in await source_blocks(uow.session, organization_id, document_id, list(pages)):
        blocks.setdefault(block.page_id, []).append(block)
    ordered: list[SourcePageWithBlocks] = []
    seen: set[UUID] = set()
    for page_id in page_ids:
        if page_id in pages and page_id not in seen:
            seen.add(page_id)
            ordered.append(SourcePageWithBlocks(pages[page_id], tuple(blocks.get(page_id, ()))))
    return PublicationSource(document, tuple(ordered))


async def read_blocks_left_unsourced(
    uow: UnitOfWork, organization_id: UUID, withdrawn_page_id: UUID
) -> list[tuple[UUID, int]]:
    """`(page_id, position)` of the archived blocks whose only sources were the withdrawn page:
    their public copies now show « Non sourcé » (decision C of E12.4, INV-8)."""
    return await blocks_left_unsourced(uow.session, organization_id, withdrawn_page_id)
