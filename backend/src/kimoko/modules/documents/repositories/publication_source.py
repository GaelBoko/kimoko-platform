"""What the publisher reads of a document to make its public copy (E11.3b1, ADR 0072).

Plain reads, no rights in the statements: the publisher runs as the system actor, after a campaign
let the request through (INV-11); RLS isolates the organisations (INV-5)."""

# ruff: noqa: S608 - constant SQL, every value is a bound parameter
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "SourceBlock",
    "SourceDocument",
    "SourcePage",
    "blocks_left_unsourced",
    "source_blocks",
    "source_document",
    "source_pages",
]


@dataclass(frozen=True, slots=True)
class SourceDocument:
    id: UUID
    slug: str
    title: str
    description: str | None
    language: str
    category: str | None
    doc_type: str | None


@dataclass(frozen=True, slots=True)
class SourcePage:
    id: UUID
    number: int | None  # None for a draft: the caller refuses it (INV-3)
    state: str
    title: str
    page_date_start: date | None
    page_date_end: date | None
    date_precision: str
    author_label: str | None
    section_label: str | None
    archived_at: datetime | None
    corrects_page_id: UUID | None
    archival_file_id: UUID | None


@dataclass(frozen=True, slots=True)
class SourceBlock:
    id: UUID
    page_id: UUID
    position: int
    type: str
    language: str
    caption: str | None
    sensitivity: str
    source_count: int  # `block_source` rows: 0 shows « Non sourcé » (INV-8)
    status: str
    origin: str
    validation_level: str
    validated_by: UUID | None
    validated_at: datetime | None
    # ProseMirror document of a `text` block (JSON: no static type).
    text_content: Mapping[str, Any] | None
    file_id: UUID | None


_DOCUMENT = text(
    "SELECT id, slug, title, description, language, category, doc_type FROM app.document"
    " WHERE organization_id = :org AND id = :document"
)
_PAGES = text(
    "SELECT id, number, state::text, title, page_date_start, page_date_end,"
    " date_precision::text, author_label, section_label, archived_at, corrects_page_id,"
    " archival_file_id FROM app.page"
    " WHERE organization_id = :org AND document_id = :document AND id = ANY(:ids)"
)
# Decision C of E12.4 (ADR 0089): a source that is a withdrawn page no longer counts, so a block
# left with no other source shows « Non sourcé » (INV-8); nothing private is written.
_LIVE_SOURCES = (
    "SELECT count(*) FROM app.block_source s JOIN app.source src ON src.id = s.source_id"
    " AND src.organization_id = s.organization_id"
    " LEFT JOIN app.page sp ON sp.id = src.archived_page_id"
    " AND sp.organization_id = src.organization_id"
    " WHERE s.block_id = b.id AND (sp.id IS NULL OR sp.state <> 'withdrawn')"
)
_LEFT_UNSOURCED = text(
    "SELECT DISTINCT b.page_id, b.position FROM app.block b"
    " JOIN app.page p ON p.id = b.page_id AND p.organization_id = b.organization_id"
    " JOIN app.block_source bs ON bs.block_id = b.id AND bs.organization_id = b.organization_id"
    " JOIN app.source src ON src.id = bs.source_id AND src.organization_id = b.organization_id"
    " WHERE b.organization_id = :org AND p.state = 'archived' AND src.archived_page_id = :page"
    f" AND ({_LIVE_SOURCES}) = 0"
)
_BLOCKS = text(
    "SELECT b.id, b.page_id, b.position, b.type::text AS type, b.language, b.caption,"
    " b.sensitivity::text AS sensitivity,"
    f" ({_LIVE_SOURCES}) AS source_count,"
    " b.status::text AS status, b.origin::text AS origin,"
    " b.validation_level::text AS validation_level, b.validated_by,"
    " b.validated_at, b.text_content, b.file_id"
    " FROM app.block b"
    " JOIN app.page p ON p.id = b.page_id AND p.organization_id = b.organization_id"
    " WHERE b.organization_id = :org AND p.document_id = :document AND b.page_id = ANY(:ids)"
    " ORDER BY b.page_id, b.position"
)


async def source_document(
    session: AsyncSession, organization_id: UUID, document_id: UUID
) -> SourceDocument | None:
    row = (
        await session.execute(_DOCUMENT, {"org": organization_id, "document": document_id})
    ).one_or_none()
    return None if row is None else SourceDocument(*row)


async def source_pages(
    session: AsyncSession, organization_id: UUID, document_id: UUID, page_ids: Sequence[UUID]
) -> list[SourcePage]:
    """The pages among `page_ids` that belong to the document, in no particular order."""
    if not page_ids:
        return []
    rows = await session.execute(
        _PAGES, {"org": organization_id, "document": document_id, "ids": list(page_ids)}
    )
    return [SourcePage(*row) for row in rows]


async def source_blocks(
    session: AsyncSession, organization_id: UUID, document_id: UUID, page_ids: Sequence[UUID]
) -> list[SourceBlock]:
    if not page_ids:
        return []
    rows = await session.execute(
        _BLOCKS, {"org": organization_id, "document": document_id, "ids": list(page_ids)}
    )
    return [
        SourceBlock(
            id=row.id,
            page_id=row.page_id,
            position=row.position,
            type=row.type,
            language=row.language,
            caption=row.caption,
            sensitivity=row.sensitivity,
            source_count=int(row.source_count),
            status=row.status,
            origin=row.origin,
            validation_level=row.validation_level,
            validated_by=row.validated_by,
            validated_at=row.validated_at,
            text_content=_content(row.text_content),
            file_id=row.file_id,
        )
        for row in rows
    ]


def _content(value: object) -> Mapping[str, Any] | None:
    return dict(value) if isinstance(value, Mapping) else None


async def blocks_left_unsourced(
    session: AsyncSession, organization_id: UUID, withdrawn_page_id: UUID
) -> list[tuple[UUID, int]]:
    """`(page_id, position)` of the archived blocks that cited the withdrawn page and have no
    other live source left (decision C of E12.4)."""
    rows = await session.execute(
        _LEFT_UNSOURCED, {"org": organization_id, "page": withdrawn_page_id}
    )
    return [(row[0], row[1]) for row in rows]
