"""Public full-text search on `pub.search_entry` (API_SPECIFICATION.md §10.1; E11.4c, ADR 0076).

One statement: the matches, their estimate and the page of results all come from the same
filtered `hits`, so nothing outside the public, active content is ranked, counted or excerpted
(INV-4, INV-9). A suspended publication keeps its search entries (only `is_active` goes false)
and an expired one keeps them until its withdrawal runs: the publication is checked here.
A page is found by its published text; its title only lifts it (the title of a page without one
is the publication's, so a title alone would bring back every page of the publication).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.public_api.snippet import MARK_END, MARK_START

__all__ = ["ESTIMATE_CAP", "SearchFilters", "SearchHitRow", "SearchResult", "search"]

ESTIMATE_CAP: Final = 1000  # `total_estimate` never counts past it (ADR 0076)
_TITLE_BONUS: Final = 0.5
_FRAGMENT: Final = (
    f"StartSel={MARK_START},StopSel={MARK_END},MaxFragments=1,MaxWords=30,MinWords=12"
)

_SEARCH: Final = text(
    "WITH query AS ("
    " SELECT websearch_to_tsquery(CAST('pub.french_unaccent' AS regconfig), :q) AS tsq),"
    " hits AS ("
    " SELECT s.page_id,"
    " CAST(ts_rank_cd(ts_filter(s.search_vector, '{b}'), query.tsq, 32) AS float8)"
    " + CASE WHEN ts_filter(s.search_vector, '{a}') @@ query.tsq"
    " THEN CAST(:title_bonus AS float8) ELSE 0 END AS score"
    " FROM pub.search_entry s CROSS JOIN query"
    " JOIN pub.publication p ON p.id = s.publication_id"
    " JOIN pub.organization o ON o.id = p.organization_id"
    " JOIN pub.page pg ON pg.id = s.page_id AND pg.publication_id = p.id"
    " WHERE s.search_vector @@ query.tsq AND ts_filter(s.search_vector, '{b}') @@ query.tsq"
    " AND p.is_active AND (p.expires_at IS NULL OR p.expires_at > :now)"
    " AND NOT pg.is_withdrawn_notice"
    " AND (CAST(:org AS text) IS NULL OR o.slug = :org)"
    " AND (CAST(:doc_type AS text) IS NULL OR s.doc_type = :doc_type)"
    " AND (CAST(:category AS text) IS NULL OR s.category = :category)"
    " AND (CAST(:date_from AS date) IS NULL OR s.page_date_start >= :date_from)"
    " AND (CAST(:date_to AS date) IS NULL OR s.page_date_start <= :date_to)),"
    " estimate AS (SELECT count(*) AS n FROM (SELECT 1 FROM hits LIMIT :cap) capped),"
    " top AS (SELECT page_id, score FROM hits"
    " WHERE CAST(:a1 AS float8) IS NULL"
    " OR (score, page_id) < (CAST(:a1 AS float8), CAST(:a2 AS uuid))"
    " ORDER BY score DESC, page_id DESC LIMIT :limit)"
    " SELECT estimate.n, r.page_id, r.score, r.org_slug, r.org_name, r.slug, r.publication_title,"
    " r.number, r.title, r.page_date_start, r.page_date_end, r.date_precision, r.citation,"
    " r.public_identifier, r.snippet, r.publication_id"
    " FROM estimate LEFT JOIN LATERAL ("
    " SELECT top.page_id, top.score, o.slug AS org_slug, o.name AS org_name, p.slug,"
    " p.title AS publication_title, pg.number, pg.title, pg.page_date_start, pg.page_date_end,"
    " pg.date_precision, pg.citation, pg.public_identifier, p.id AS publication_id,"
    " ts_headline(CAST('pub.french_unaccent' AS regconfig),"
    " translate(s.public_text, :marks, ''), query.tsq, :fragment) AS snippet"
    " FROM top CROSS JOIN query"
    " JOIN pub.search_entry s ON s.page_id = top.page_id"
    " JOIN pub.page pg ON pg.id = top.page_id"
    " JOIN pub.publication p ON p.id = pg.publication_id"
    " JOIN pub.organization o ON o.id = p.organization_id) r ON true"
    " ORDER BY r.score DESC, r.page_id DESC"
)


@dataclass(frozen=True, slots=True)
class SearchFilters:
    q: str
    org: str | None = None
    doc_type: str | None = None
    category: str | None = None
    date_from: date | None = None
    date_to: date | None = None


@dataclass(frozen=True, slots=True)
class SearchHitRow:
    page_id: UUID  # the keyset only, never in a response body
    score: float
    org_slug: str
    org_name: str
    slug: str
    publication_title: str
    number: int
    title: str | None
    page_date_start: date | None
    page_date_end: date | None
    date_precision: str | None
    citation: str
    public_identifier: str
    snippet: str  # marked by the database, not yet escaped
    publication_id: UUID  # the surrogate key of the cache only


@dataclass(frozen=True, slots=True)
class SearchResult:
    hits: list[SearchHitRow]
    total_estimate: int


async def search(
    session: AsyncSession,
    *,
    now: datetime,
    filters: SearchFilters,
    after: tuple[float, UUID] | None,
    limit: int,
) -> SearchResult:
    """The `limit` best pages after `after` (score descending, then page id), and the estimate."""
    rows = (
        await session.execute(
            _SEARCH,
            {
                "q": filters.q,
                "now": now,
                "org": filters.org,
                "doc_type": filters.doc_type,
                "category": filters.category,
                "date_from": filters.date_from,
                "date_to": filters.date_to,
                "title_bonus": _TITLE_BONUS,
                "cap": ESTIMATE_CAP,
                "a1": after[0] if after else None,
                "a2": after[1] if after else None,
                "limit": limit,
                "marks": MARK_START + MARK_END,
                "fragment": _FRAGMENT,
            },
        )
    ).all()
    total = int(rows[0][0]) if rows else 0
    hits = [
        SearchHitRow(
            page_id=row[1],
            score=float(row[2]),
            org_slug=row[3],
            org_name=row[4],
            slug=row[5],
            publication_title=row[6],
            number=row[7],
            title=row[8],
            page_date_start=row[9],
            page_date_end=row[10],
            date_precision=row[11],
            citation=row[12],
            public_identifier=row[13],
            snippet=row[14] or "",
            publication_id=row[15],
        )
        for row in rows
        if row[1] is not None
    ]
    return SearchResult(hits=hits, total_estimate=total)
