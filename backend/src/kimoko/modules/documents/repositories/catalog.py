"""What a publication scope is resolved against: the pages and blocks of one document (E10.2a).

Plain reads, no rights in the statements: the caller read the document with its rights and checked
`publication.request` first (INV-4); RLS isolates the organisations (INV-5)."""

from __future__ import annotations

# ruff: noqa: S608 - constant SQL, every value is a bound parameter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.documents.repositories.blocks import NO_LIVE_SOURCE

__all__ = ["CatalogBlock", "CatalogPage", "block_texts", "blocks_of", "pages_of"]


@dataclass(frozen=True, slots=True)
class CatalogPage:
    id: UUID
    number: int | None  # None for a draft (INV-2: the number comes with the archiving)
    state: str
    archival_file_id: UUID | None = None  # the PDF/A of an archived page
    archived_at: datetime | None = None  # the pages archived after a campaign (H-03, E11.7)
    corrects_page_id: UUID | None = None  # an erratum (P7): the errata of a future page (E11.7b)


@dataclass(frozen=True, slots=True)
class CatalogBlock:
    id: UUID
    page_id: UUID
    sensitivity: str
    unsourced: bool  # no `block_source` but to a withdrawn page (INV-8, decision C)
    position: int  # in its page, for the targets of a check result
    file_id: UUID | None = None  # image, PDF or audio blocks


_PAGES = text(
    "SELECT id, number, state::text, archival_file_id, archived_at, corrects_page_id"
    " FROM app.page"
    " WHERE organization_id = :org AND document_id = :document"
    " ORDER BY number NULLS LAST, draft_position, id"
)
_BLOCKS = text(
    "SELECT b.id, b.page_id, b.sensitivity::text,"
    " " + NO_LIVE_SOURCE + ", b.position,"  # decision C: a withdrawn page is no source
    " b.file_id"
    " FROM app.block b"
    " JOIN app.page p ON p.id = b.page_id AND p.organization_id = b.organization_id"
    " WHERE b.organization_id = :org AND p.document_id = :document"
    " ORDER BY p.number NULLS LAST, p.draft_position, p.id, b.position"
)


async def pages_of(
    session: AsyncSession, organization_id: UUID, document_id: UUID
) -> list[CatalogPage]:
    rows = await session.execute(_PAGES, {"org": organization_id, "document": document_id})
    return [CatalogPage(*row) for row in rows]


async def blocks_of(
    session: AsyncSession, organization_id: UUID, document_id: UUID
) -> list[CatalogBlock]:
    rows = await session.execute(_BLOCKS, {"org": organization_id, "document": document_id})
    return [CatalogBlock(*row) for row in rows]


async def block_texts(
    session: AsyncSession, organization_id: UUID, block_ids: Sequence[UUID]
) -> dict[UUID, str]:
    """The plain text of the text blocks among `block_ids` (what an author typed)."""
    if not block_ids:
        return {}
    rows = await session.execute(
        text(
            "SELECT id, text_plain FROM app.block WHERE organization_id = :org"
            " AND id = ANY(:ids) AND text_plain IS NOT NULL"
        ),
        {"org": organization_id, "ids": list(block_ids)},
    )
    return {UUID(str(row[0])): str(row[1]) for row in rows}
