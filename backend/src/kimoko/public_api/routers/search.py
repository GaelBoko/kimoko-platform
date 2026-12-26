"""Public search across organisations (API_SPECIFICATION.md §10.1, P9; E11.4c, ADR 0076).

Only what `pub.search_entry` holds of active, unexpired publications, withdrawn notices aside
(INV-9). Results, snippets and `total_estimate` come from one filtered statement. The query is
never logged (DEP-10); the route is limited to 60 requests a minute per address (§10.4).
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import clock
from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.public_api.dependencies import (
    CursorSigner,
    PublicLinks,
    cursor_scope,
    cursor_signer,
    public_links,
    public_session,
)
from kimoko.public_api.repositories import search as repository
from kimoko.public_api.repositories.search import SearchFilters, SearchHitRow
from kimoko.public_api.responses import cached_json
from kimoko.public_api.schemas import (
    Citation,
    DateRange,
    OrganizationBrief,
    PublicationBrief,
    SearchHit,
    SearchResults,
)
from kimoko.public_api.snippet import render_snippet, validate_query

__all__ = ["router"]

router = APIRouter(tags=["recherche"])

DEFAULT_LIMIT: Final = 50
MAX_LIMIT: Final = 100
_SLUG: Final = r"^[a-z0-9][a-z0-9-]{0,99}$"


def _after(values: tuple[object, ...]) -> tuple[float, UUID]:
    if len(values) != 2 or not all(isinstance(v, str) for v in values):
        raise KimokoError(ErrorCode.INVALID_CURSOR)
    try:
        return float(str(values[0])), UUID(str(values[1]))
    except ValueError as exc:
        raise KimokoError(ErrorCode.INVALID_CURSOR) from exc


def _hit(row: SearchHitRow, links: PublicLinks) -> SearchHit:
    return SearchHit(
        publication=PublicationBrief(
            org=OrganizationBrief(slug=row.org_slug, name=row.org_name),
            slug=row.slug,
            title=row.publication_title,
        ),
        number=row.number,
        title=row.title,
        date=DateRange(
            start=row.page_date_start, end=row.page_date_end, precision=row.date_precision
        ),
        snippet=render_snippet(row.snippet),
        citation=Citation(text=row.citation, public_identifier=row.public_identifier),
        permalink=links.permalink(row.org_slug, row.slug, row.number),
        page=links.page(row.org_slug, row.slug, row.number),
    )


@router.get("/search", response_model=SearchResults)
async def search(
    request: Request,
    session: Annotated[AsyncSession, Depends(public_session)],
    signer: Annotated[CursorSigner, Depends(cursor_signer)],
    links: Annotated[PublicLinks, Depends(public_links)],
    q: Annotated[str, Query(max_length=1000)],
    org: Annotated[str | None, Query(pattern=_SLUG)] = None,
    type: Annotated[str | None, Query(max_length=100)] = None,  # the documented name (§10.1)
    category: Annotated[str | None, Query(max_length=100)] = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> Response:
    query = validate_query(q)
    if date_from is not None and date_to is not None and date_from > date_to:
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("from", "INVALID", "invalid")]
        )
    filters = SearchFilters(
        q=query, org=org, doc_type=type, category=category, date_from=date_from, date_to=date_to
    )
    scope = cursor_scope(
        "search",
        q=query,
        org=org,
        type=type,
        category=category,
        date_from=date_from.isoformat() if date_from else None,
        date_to=date_to.isoformat() if date_to else None,
    )
    after = _after(signer.decode(cursor, scope)) if cursor is not None else None
    result = await repository.search(
        session, now=clock.now(), filters=filters, after=after, limit=limit + 1
    )
    more = len(result.hits) > limit
    hits = result.hits[:limit]
    next_cursor = (
        signer.encode(scope, [repr(hits[-1].score), str(hits[-1].page_id)])
        if more and hits
        else None
    )
    return cached_json(
        request,
        SearchResults(
            items=[_hit(row, links) for row in hits],
            next_cursor=next_cursor,
            total_estimate=result.total_estimate,
        ),
        publication_ids=[row.publication_id for row in hits],
    )
