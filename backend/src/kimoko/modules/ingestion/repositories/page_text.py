"""`app.page_text` (DATABASE_DESIGN.md §14, DB-14; E6.2). The only code that knows the table.

A text is added, never changed: the one thing that changes is `is_current`, cleared on the old row
before the new one is inserted (`uq_page_text_current` allows one current row per block).
`erase_of_page` deletes every text of a page whose key is erased (E12.4c, decision A, ADR 0091;
`trg_page_text_erasure` refuses it for any other page).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "CurrentText",
    "current_of_page",
    "current_of_pages",
    "erase_of_page",
    "insert_current",
    "run_exists",
]

_RUN_EXISTS = text(
    "SELECT 1 FROM app.page_text WHERE block_id = :block AND organization_id = :org"
    " AND engine = :engine AND engine_version = :version"
)
_CLEAR_CURRENT = text(
    "UPDATE app.page_text SET is_current = false"
    " WHERE block_id = :block AND organization_id = :org AND is_current"
)
_CURRENT = text(
    "SELECT block_id, engine, engine_version, plain_text, quality_score, layout_file_id"
    " FROM app.page_text WHERE page_id = :page AND organization_id = :org AND is_current"
)
_ERASE = text(
    "DELETE FROM app.page_text WHERE page_id = :page AND organization_id = :org"
    " RETURNING layout_file_id"
)
_INSERT = text(
    "INSERT INTO app.page_text (id, organization_id, page_id, block_id, engine, engine_version,"
    " plain_text, quality_score, layout_file_id) VALUES (:id, :org, :page, :block, :engine,"
    " :version, :text, :quality, :layout)"
)


@dataclass(frozen=True, slots=True)
class CurrentText:
    block_id: UUID
    engine: str
    engine_version: str
    plain_text: str
    quality_score: float | None
    layout_file_id: UUID | None


async def current_of_page(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> list[CurrentText]:
    """The current text of each block of a page that has one."""
    rows = await session.execute(_CURRENT, {"page": page_id, "org": organization_id})
    return [CurrentText(*row) for row in rows.all()]


async def run_exists(
    session: AsyncSession,
    organization_id: UUID,
    block_id: UUID,
    engine: str,
    engine_version: str,
) -> bool:
    found = await session.execute(
        _RUN_EXISTS,
        {"block": block_id, "org": organization_id, "engine": engine, "version": engine_version},
    )
    return found.first() is not None


async def insert_current(
    session: AsyncSession,
    organization_id: UUID,
    *,
    text_id: UUID,
    page_id: UUID,
    block_id: UUID,
    engine: str,
    engine_version: str,
    plain_text: str,
    quality_score: float | None,
    layout_file_id: UUID | None = None,
) -> None:
    """The new run becomes the current text of the block; the previous one stays, not current."""
    await session.execute(_CLEAR_CURRENT, {"block": block_id, "org": organization_id})
    await session.execute(
        _INSERT,
        {
            "id": text_id,
            "org": organization_id,
            "page": page_id,
            "block": block_id,
            "engine": engine,
            "version": engine_version,
            "text": plain_text,
            "quality": quality_score,
            "layout": layout_file_id,
        },
    )


async def current_of_pages(
    session: AsyncSession, organization_id: UUID, page_ids: Sequence[UUID]
) -> list[tuple[UUID, CurrentText]]:
    """The current text of each block of several pages, with the page of each (one read)."""
    if not page_ids:
        return []
    rows = await session.execute(
        text(
            "SELECT page_id, block_id, engine, engine_version, plain_text, quality_score,"
            " layout_file_id FROM app.page_text WHERE organization_id = :org"
            " AND page_id = ANY(:pages) AND is_current ORDER BY page_id, block_id"
        ),
        {"org": organization_id, "pages": list(page_ids)},
    )
    return [(UUID(str(row[0])), CurrentText(*row[1:])) for row in rows.all()]


async def erase_of_page(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> tuple[int, frozenset[UUID]]:
    """Every text of the page deleted: how many, and the layout files they named."""
    rows = (await session.execute(_ERASE, {"page": page_id, "org": organization_id})).all()
    return len(rows), frozenset(r.layout_file_id for r in rows if r.layout_file_id is not None)
