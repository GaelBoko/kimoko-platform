"""The private search query (DATABASE_DESIGN.md §14; ARCHITECTURE.md §12.10; INV-4, R21).

One statement: the rights are sub-selects of the same query, before the ranking, the count and the
keyset (never a filter on a result already ranked or counted). Archived pages are read in
`page_text.search_vector` (FTS `french_unaccent`), drafts of the viewer in `block.text_plain`
(`pg_trgm`, word similarity); a page shows its best block.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Float,
    Integer,
    Select,
    String,
    Uuid,
    and_,
    cast,
    func,
    literal,
    select,
    tuple_,
    union_all,
)
from sqlalchemy.dialects.postgresql import REGCONFIG
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.operators import custom_op

from kimoko.modules.search.domain.model import MARK_END, MARK_START, SearchFilters, SearchState
from kimoko.modules.search.repositories.tables import blk, doc, page_text, pg

__all__ = ["HitRow", "search_hits"]

_CONFIG = cast(literal("app.french_unaccent"), REGCONFIG)
_TITLE_BONUS = 0.5  # a title that matches lifts the page above its siblings
_FRAGMENT = f"StartSel={MARK_START},StopSel={MARK_END},MaxFragments=1,MaxWords=30,MinWords=12"
_WHOLE = f"StartSel={MARK_START},StopSel={MARK_END},HighlightAll=true"
_WORD_SIMILAR: custom_op[bool] = custom_op("<%", precedence=5, is_comparison=True)

_COLUMNS = (
    "page_id",
    "document_id",
    "document_title",
    "page_state",
    "page_number",
    "page_title",
    "archived_at",
    "block_id",
    "block_position",
    "plain_text",
    "rank",
)


@dataclass(frozen=True, slots=True)
class HitRow:
    page_id: UUID
    document_id: UUID
    document_title: str
    page_state: str
    page_number: int | None
    page_title: str
    archived_at: datetime | None
    block_id: UUID
    plain_text_marked: str  # the whole text, matches marked
    snippet_marked: str
    rank: float
    total: int


def _page_filters(
    filters: SearchFilters, organization_id: UUID, block_type: ColumnElement[Any]
) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = [pg.c.organization_id == organization_id]
    if filters.document_id is not None:
        clauses.append(pg.c.document_id == filters.document_id)
    if filters.block_type is not None:
        clauses.append(block_type == filters.block_type.value)
    if filters.date_from is not None:
        clauses.append(func.coalesce(pg.c.page_date_end, pg.c.page_date_start) >= filters.date_from)
    if filters.date_to is not None:
        clauses.append(pg.c.page_date_start <= filters.date_to)
    return clauses


def _select(rank: ColumnElement[Any], text_column: ColumnElement[Any]) -> Select[Any]:
    return select(
        pg.c.id.label("page_id"),
        pg.c.document_id.label("document_id"),
        doc.c.title.label("document_title"),
        cast(pg.c.state, String).label("page_state"),
        pg.c.number.label("page_number"),
        pg.c.title.label("page_title"),
        pg.c.archived_at.label("archived_at"),
        blk.c.id.label("block_id"),
        blk.c.position.label("block_position"),
        text_column.label("plain_text"),
        cast(rank, Float).label("rank"),
    )


def _archived(
    tsquery: ColumnElement[Any],
    organization_id: UUID,
    filters: SearchFilters,
    readable: Select[Any],
) -> Select[Any]:
    # Text rank in [0, 1) (flag 32), then a flat bonus when the title matches too.
    title_match = cast(func.to_tsvector(_CONFIG, pg.c.title).op("@@")(tsquery), Integer)
    rank = func.ts_rank_cd(page_text.c.search_vector, tsquery, 32) + _TITLE_BONUS * title_match
    return (
        _select(rank, page_text.c.plain_text)
        .select_from(page_text)
        .join(
            blk,
            and_(
                blk.c.id == page_text.c.block_id,
                blk.c.organization_id == page_text.c.organization_id,
            ),
        )
        .join(
            pg,
            and_(
                pg.c.id == page_text.c.page_id, pg.c.organization_id == page_text.c.organization_id
            ),
        )
        .join(
            doc, and_(doc.c.id == pg.c.document_id, doc.c.organization_id == pg.c.organization_id)
        )
        .where(
            page_text.c.is_current,
            page_text.c.organization_id == organization_id,
            page_text.c.search_vector.op("@@")(tsquery),
            pg.c.state == "archived",  # withdrawn pages stay out (H-02)
            pg.c.document_id.in_(readable),
            *_page_filters(filters, organization_id, blk.c.type),
        )
    )


def _drafts(
    text: str, organization_id: UUID, filters: SearchFilters, drafts: Select[Any]
) -> Select[Any]:
    needle = literal(text)
    rank = func.word_similarity(needle, blk.c.text_plain)
    return (
        _select(rank, blk.c.text_plain)
        .select_from(blk)
        .join(pg, and_(pg.c.id == blk.c.page_id, pg.c.organization_id == blk.c.organization_id))
        .join(
            doc, and_(doc.c.id == pg.c.document_id, doc.c.organization_id == pg.c.organization_id)
        )
        .where(
            blk.c.organization_id == organization_id,
            blk.c.text_plain.is_not(None),
            _WORD_SIMILAR(needle, blk.c.text_plain),
            pg.c.state == "draft",
            pg.c.id.in_(drafts),
            *_page_filters(filters, organization_id, blk.c.type),
        )
    )


async def search_hits(
    session: AsyncSession,
    organization_id: UUID,
    text: str,
    filters: SearchFilters,
    *,
    readable: Select[Any],
    drafts: Select[Any],
    after_score: float | None,
    after_page: UUID | None,
    limit: int,
) -> list[HitRow]:
    """At most `limit` pages by decreasing score, each with its best block; `total` counts the
    matching pages inside the same rights (INV-4)."""
    tsquery = func.websearch_to_tsquery(_CONFIG, text)
    parts: list[Select[Any]] = []
    if filters.state in (SearchState.ARCHIVED, SearchState.ALL):
        parts.append(_archived(tsquery, organization_id, filters, readable))
    if filters.state in (SearchState.DRAFT, SearchState.ALL):
        parts.append(_drafts(text, organization_id, filters, drafts))
    hits = union_all(*parts).cte("hits") if len(parts) > 1 else parts[0].cte("hits")
    h = hits.c
    best = (
        select(*(h[name] for name in _COLUMNS))
        .distinct(h.page_id)
        .order_by(h.page_id, h.rank.desc(), h.block_position)
        .cte("best")
    )
    b = best.c
    ranked = select(
        *(b[name] for name in _COLUMNS),
        select(func.count()).select_from(best).scalar_subquery().label("total"),
    )
    if after_score is not None and after_page is not None:
        ranked = ranked.where(
            tuple_(b.rank, b.page_id)
            < tuple_(literal(after_score, Float), literal(after_page, Uuid))
        )
    page = ranked.order_by(b.rank.desc(), b.page_id.desc()).limit(limit).subquery("page")
    p = page.c
    marked_source = p.plain_text
    headline_query = tsquery
    outer = select(
        p.page_id,
        p.document_id,
        p.document_title,
        p.page_state,
        p.page_number,
        p.page_title,
        p.archived_at,
        p.block_id,
        func.ts_headline(_CONFIG, marked_source, headline_query, literal(_WHOLE)),
        func.ts_headline(_CONFIG, marked_source, headline_query, literal(_FRAGMENT)),
        p.rank,
        p.total,
    ).order_by(p.rank.desc(), p.page_id.desc())
    rows = (await session.execute(outer)).all()
    return [HitRow(*row) for row in rows]  # type: ignore[call-arg]
