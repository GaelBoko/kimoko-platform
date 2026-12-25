"""The public pages of a publication (API_SPECIFICATION.md §10.1, §10.2; E11.4b).

Always read under a publication the caller resolved first (`catalog.read_publication`: active,
not expired); a page is addressed by its definitive number (R6, H-18). Static SQL, every value a
parameter; the keyset comes after the publication filter.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Final, Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "BlockRow",
    "Neighbours",
    "Order",
    "PageRow",
    "PageSummaryRow",
    "block_media_key",
    "list_pages",
    "neighbours",
    "read_blocks",
    "read_page",
]

type Order = Literal["number", "chronology"]

_SUMMARY: Final = (
    "SELECT number, title, page_date_start, page_date_end, date_precision, is_partial,"
    " is_withdrawn_notice, thumbnail_key IS NOT NULL FROM pub.page"
    " WHERE publication_id = :publication"
)
_LIST: Final = {
    "number": text(
        _SUMMARY + " AND (CAST(:a2 AS integer) IS NULL OR number > CAST(:a2 AS integer))"
        " ORDER BY number LIMIT :limit"
    ),
    "chronology": text(
        _SUMMARY + " AND (CAST(:a2 AS integer) IS NULL"
        " OR (coalesce(page_date_start, DATE 'infinity'), number)"
        " > (CAST(:a1 AS date), CAST(:a2 AS integer)))"
        " ORDER BY coalesce(page_date_start, DATE 'infinity'), number LIMIT :limit"
    ),
}
_PAGE: Final = text(
    "SELECT id, number, title, page_date_start, page_date_end, date_precision, archived_at,"
    " citation, public_identifier, is_partial, is_withdrawn_notice, withdrawn_notice,"
    " public_copy_key, light_copy_key, thumbnail_key, word_positions_key, public_sha256,"
    " errata_page_number, corrects_page_number"
    " FROM pub.page WHERE publication_id = :publication AND number = :number"
)
_BLOCKS: Final = text(
    "SELECT position, type, text_html, media_key IS NOT NULL, caption, language, status, origin,"
    " validation_level, validated_by_name, validated_at, is_unsourced, sources,"
    " attribution_labels FROM pub.block WHERE page_id = :page ORDER BY position"
)
_NEIGHBOURS: Final = text(
    "SELECT max(number) FILTER (WHERE number < :number),"
    " min(number) FILTER (WHERE number > :number)"
    " FROM pub.page WHERE publication_id = :publication"
)
_MEDIA: Final = text(
    "SELECT b.media_key FROM pub.block b JOIN pub.page p ON p.id = b.page_id"
    " WHERE p.publication_id = :publication AND p.number = :number AND b.position = :position"
)


@dataclass(frozen=True, slots=True)
class PageSummaryRow:
    number: int
    title: str | None
    date_start: date | None
    date_end: date | None
    date_precision: str | None
    is_partial: bool
    is_withdrawn: bool
    has_thumbnail: bool


@dataclass(frozen=True, slots=True)
class PageRow:
    id: UUID  # internal to the public zone: never returned
    number: int
    title: str | None
    date_start: date | None
    date_end: date | None
    date_precision: str | None
    archived_at: datetime
    citation: str
    public_identifier: str
    is_partial: bool
    is_withdrawn: bool
    withdrawn_notice: str | None
    public_copy_key: str | None
    light_copy_key: str | None
    thumbnail_key: str | None
    word_positions_key: str | None
    public_sha256: str | None
    errata_page_number: int | None
    corrects_page_number: int | None


@dataclass(frozen=True, slots=True)
class BlockRow:
    position: int
    type: str
    text_html: str | None
    has_media: bool
    caption: str | None
    language: str | None
    status: str
    origin: str
    validation_level: str
    validated_by_name: str | None
    validated_at: datetime | None
    is_unsourced: bool
    sources: list[dict[str, object]]
    attribution_labels: list[dict[str, object]]


@dataclass(frozen=True, slots=True)
class Neighbours:
    previous_number: int | None
    next_number: int | None


async def list_pages(
    session: AsyncSession,
    *,
    publication_id: UUID,
    order: Order,
    after: tuple[date, int] | None,
    limit: int,
) -> list[PageSummaryRow]:
    params = {
        "publication": publication_id,
        "a1": after[0] if after else None,
        "a2": after[1] if after else None,
        "limit": limit,
    }
    rows = await session.execute(_LIST[order], params)
    return [PageSummaryRow(*row) for row in rows]


async def read_page(session: AsyncSession, *, publication_id: UUID, number: int) -> PageRow | None:
    params = {"publication": publication_id, "number": number}
    row = (await session.execute(_PAGE, params)).one_or_none()
    if row is None:
        return None
    values = list(row)
    values[16] = str(values[16]).strip() if values[16] is not None else None  # char(64)
    return PageRow(*values)


async def read_blocks(session: AsyncSession, *, page_id: UUID) -> list[BlockRow]:
    rows = await session.execute(_BLOCKS, {"page": page_id})
    return [
        BlockRow(
            position=row[0],
            type=row[1],
            text_html=row[2],
            has_media=row[3],
            caption=row[4],
            language=row[5],
            status=row[6],
            origin=row[7],
            validation_level=row[8],
            validated_by_name=row[9],
            validated_at=row[10],
            is_unsourced=row[11],
            sources=list(row[12] or []),
            attribution_labels=list(row[13] or []),
        )
        for row in rows
    ]


async def neighbours(session: AsyncSession, *, publication_id: UUID, number: int) -> Neighbours:
    params = {"publication": publication_id, "number": number}
    row = (await session.execute(_NEIGHBOURS, params)).one()
    return Neighbours(row[0], row[1])


async def block_media_key(
    session: AsyncSession, *, publication_id: UUID, number: int, position: int
) -> str | None:
    params = {"publication": publication_id, "number": number, "position": position}
    found: str | None = (await session.execute(_MEDIA, params)).scalar_one_or_none()
    return found
