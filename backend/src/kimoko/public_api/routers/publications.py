"""Catalogue of the public API (API_SPECIFICATION.md §10.1; E11.4a): organisations having an
active publication, and the publications. A withdrawn, suspended or expired publication answers
404, as an unknown one (API-17). No exact counter beyond what a publication shows of itself."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import clock
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.public_api.dependencies import (
    CursorSigner,
    cursor_scope,
    cursor_signer,
    public_session,
)
from kimoko.public_api.repositories import catalog
from kimoko.public_api.repositories.catalog import PublicationFilters, PublicationRow
from kimoko.public_api.responses import cached_json
from kimoko.public_api.schemas import (
    DateRange,
    OrganizationBrief,
    OrganizationList,
    OrganizationPage,
    PublicationDetail,
    PublicationList,
    PublicationSummary,
)

__all__ = ["router"]

router = APIRouter(tags=["catalogue"])

DEFAULT_LIMIT: Final = 50
MAX_LIMIT: Final = 200
_DOWNLOAD_ALLOWED: Final = "download_allowed"
_SLUG: Final = r"^[a-z0-9][a-z0-9-]{0,99}$"

Session = Annotated[AsyncSession, Depends(public_session)]
Signer = Annotated[CursorSigner, Depends(cursor_signer)]
Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT)]
Cursor = Annotated[str | None, Query(max_length=2048)]


def _pair(values: tuple[object, ...]) -> tuple[str, str]:
    if len(values) != 2 or not all(isinstance(v, str) for v in values):
        raise KimokoError(ErrorCode.INVALID_CURSOR)
    return str(values[0]), str(values[1])


def _summary(row: PublicationRow) -> dict[str, object]:
    return {
        "org": OrganizationBrief(slug=row.org_slug, name=row.org_name),
        "slug": row.slug,
        "title": row.title,
        "description": row.description,
        "category": row.category,
        "doc_type": row.doc_type,
        "language": row.language,
        "date": DateRange(start=row.date_start, end=row.date_end, precision=row.date_precision),
        "published_at": row.published_at,
        "public_page_count": row.public_page_count,
    }


def _sort_key(row: PublicationRow, sort: catalog.Sort) -> tuple[str, str]:
    if sort == "recent":
        return row.published_at.isoformat(), str(row.id)
    if sort == "title":
        return row.title, str(row.id)
    return (row.date_start or date(9999, 12, 31)).isoformat(), str(row.id)


@router.get("/organizations", response_model=OrganizationList)
async def list_organizations(
    request: Request,
    session: Session,
    signer: Signer,
    cursor: Cursor = None,
    limit: Limit = DEFAULT_LIMIT,
) -> Response:
    scope = cursor_scope("organizations")
    after = None
    if cursor is not None:
        (after_slug,) = _single(signer.decode(cursor, scope))
        after = after_slug
    rows = await catalog.list_organizations(session, now=clock.now(), after=after, limit=limit + 1)
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = signer.encode(scope, [rows[-1].slug]) if more and rows else None
    items = [OrganizationBrief(slug=r.slug, name=r.name) for r in rows]
    return cached_json(request, OrganizationList(items=items, next_cursor=next_cursor))


def _single(values: tuple[object, ...]) -> tuple[str]:
    if len(values) != 1 or not isinstance(values[0], str):
        raise KimokoError(ErrorCode.INVALID_CURSOR)
    return (values[0],)


@router.get(
    "/organizations/{org_slug}",
    response_model=OrganizationPage,
    responses={404: {"description": "Organisation inconnue ou sans publication active"}},
)
async def read_organization(request: Request, session: Session, org_slug: str) -> Response:
    row = await catalog.read_organization(session, now=clock.now(), slug=org_slug)
    if row is None:
        raise NotFoundError()
    return cached_json(
        request, OrganizationPage(slug=row.slug, name=row.name, presentation=row.presentation)
    )


@router.get("/publications", response_model=PublicationList)
async def list_publications(
    request: Request,
    session: Session,
    signer: Signer,
    org: Annotated[str | None, Query(pattern=_SLUG)] = None,
    type: Annotated[str | None, Query(max_length=100)] = None,  # the documented name (§10.1)
    category: Annotated[str | None, Query(max_length=100)] = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    sort: Literal["recent", "title", "date"] = "recent",
    cursor: Cursor = None,
    limit: Limit = DEFAULT_LIMIT,
) -> Response:
    filters = PublicationFilters(
        org=org, doc_type=type, category=category, date_from=date_from, date_to=date_to, q=q
    )
    scope = cursor_scope(
        "publications",
        org=org,
        type=type,
        category=category,
        date_from=date_from.isoformat() if date_from else None,
        date_to=date_to.isoformat() if date_to else None,
        q=q,
        sort=sort,
    )
    after = _pair(signer.decode(cursor, scope)) if cursor is not None else None
    rows = await catalog.list_publications(
        session, now=clock.now(), filters=filters, sort=sort, after=after, limit=limit + 1
    )
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = signer.encode(scope, list(_sort_key(rows[-1], sort))) if more and rows else None
    items = [PublicationSummary.model_validate(_summary(row)) for row in rows]
    return cached_json(
        request,
        PublicationList(items=items, next_cursor=next_cursor),
        publication_ids=[row.id for row in rows],
    )


@router.get(
    "/publications/{org_slug}/{slug}",
    response_model=PublicationDetail,
    responses={404: {"description": "Publication inconnue, retirée, suspendue ou expirée"}},
)
async def read_publication(
    request: Request, session: Session, org_slug: str, slug: str
) -> Response:
    row = await catalog.read_publication(session, now=clock.now(), org=org_slug, slug=slug)
    if row is None:
        raise NotFoundError()  # API-17: no public mention of a moderation or an end
    detail = PublicationDetail.model_validate(
        {
            **_summary(row),
            "license": row.license,
            "download_terms": row.download_terms,
            "download_allowed": row.download_terms == _DOWNLOAD_ALLOWED,
            "expires_at": row.expires_at,
        }
    )
    return cached_json(request, detail, publication_ids=[row.id])
