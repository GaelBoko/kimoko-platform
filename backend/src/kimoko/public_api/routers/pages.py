"""Public pages (API_SPECIFICATION.md §10.1, §10.2; E11.4b, ADR 0075).

Every route resolves the publication first (active, not expired: API-17, else 404) and addresses
a page by its definitive number (R6). A withdrawn page (H-02) answers with its notice and no
block. Files go out by `302` to a short presigned URL, never cached; `public_copy` only when the
publication allows the download. The word positions are returned by the API itself.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import clock
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.public_api.bucket import PublicReaderBucket
from kimoko.public_api.citation import CITATION_MEDIA_TYPES, CitedPage, cite
from kimoko.public_api.dependencies import (
    CursorSigner,
    PublicLinks,
    cursor_scope,
    cursor_signer,
    public_bucket,
    public_links,
    public_session,
)
from kimoko.public_api.repositories import catalog, pages
from kimoko.public_api.repositories.catalog import PublicationRow
from kimoko.public_api.repositories.pages import BlockRow, PageRow
from kimoko.public_api.responses import cached_bytes, cached_json, redirect
from kimoko.public_api.schemas import (
    BlockMedia,
    Citation,
    DateRange,
    OrganizationBrief,
    PageBlock,
    PageLink,
    PageList,
    PageNavigation,
    PageSummary,
    PublicationBrief,
    PublicPage,
    Trust,
)

__all__ = ["router"]

router = APIRouter(tags=["pages"])

DEFAULT_LIMIT: Final = 50
MAX_LIMIT: Final = 200
_DOWNLOAD_ALLOWED: Final = "download_allowed"
# Undated pages last: `date.max`, which asyncpg sends as PostgreSQL's `infinity`, as the SQL's
# `DATE 'infinity'` sentinel.
_UNDATED: Final = date.max
_JSON: Final = "application/json"

Session = Annotated[AsyncSession, Depends(public_session)]
Signer = Annotated[CursorSigner, Depends(cursor_signer)]
Links = Annotated[PublicLinks, Depends(public_links)]
Bucket = Annotated[PublicReaderBucket, Depends(public_bucket)]
Number = Annotated[int, Path(ge=1, le=2_147_483_647)]
_NOT_FOUND: Final[dict[int | str, dict[str, object]]] = {
    404: {"description": "Publication ou page absente du portail"}
}


async def _publication(session: Session, org_slug: str, slug: str) -> PublicationRow:
    found = await catalog.read_publication(session, now=clock.now(), org=org_slug, slug=slug)
    if found is None:
        raise NotFoundError()  # API-17
    return found


async def _page(session: Session, publication: PublicationRow, number: int) -> PageRow:
    found = await pages.read_page(session, publication_id=publication.id, number=number)
    if found is None:
        raise NotFoundError()
    return found


@router.get("/publications/{org_slug}/{slug}/pages", response_model=PageList, responses=_NOT_FOUND)
async def list_pages(
    request: Request,
    session: Session,
    signer: Signer,
    links: Links,
    org_slug: str,
    slug: str,
    order: Literal["number", "chronology"] = "number",
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> Response:
    publication = await _publication(session, org_slug, slug)
    scope = cursor_scope("pages", org=org_slug, slug=slug, order=order)
    after = _after(signer.decode(cursor, scope)) if cursor is not None else None
    rows = await pages.list_pages(
        session, publication_id=publication.id, order=order, after=after, limit=limit + 1
    )
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = None
    if more and rows:
        last = rows[-1]
        next_cursor = signer.encode(scope, [(last.date_start or _UNDATED).isoformat(), last.number])
    items = [
        PageSummary(
            number=row.number,
            title=row.title,
            date=DateRange(start=row.date_start, end=row.date_end, precision=row.date_precision),
            is_partial=row.is_partial,
            withdrawn=row.is_withdrawn,
            thumbnail=(
                f"{links.page(org_slug, slug, row.number)}/files/thumbnail"
                if row.has_thumbnail
                else None
            ),
        )
        for row in rows
    ]
    return cached_json(
        request, PageList(items=items, next_cursor=next_cursor), publication_ids=[publication.id]
    )


def _after(values: tuple[object, ...]) -> tuple[date, int]:
    """The keyset of a page cursor: the (undated-last) date and the number."""
    if (
        len(values) != 2
        or not isinstance(values[0], str)
        or not isinstance(values[1], int)
        or isinstance(values[1], bool)
    ):
        raise KimokoError(ErrorCode.INVALID_CURSOR)
    try:
        return date.fromisoformat(values[0]), values[1]
    except ValueError:
        raise KimokoError(ErrorCode.INVALID_CURSOR) from None


def _block(row: BlockRow, page_path: str) -> PageBlock:
    return PageBlock(
        position=row.position,
        type=row.type,
        html=row.text_html,
        media=BlockMedia(light=f"{page_path}/blocks/{row.position}/media")
        if row.has_media
        else None,
        caption=row.caption,
        language=row.language,
        trust=Trust(
            status=row.status,
            origin=row.origin,
            validation_level=row.validation_level,
            validated_by=row.validated_by_name,
            validated_at=row.validated_at,
        ),
        unsourced=row.is_unsourced,
        sources=row.sources,
        attribution_labels=row.attribution_labels,
    )


@router.get(
    "/publications/{org_slug}/{slug}/pages/{number}",
    response_model=PublicPage,
    responses=_NOT_FOUND,
)
async def read_page(
    request: Request, session: Session, links: Links, org_slug: str, slug: str, number: Number
) -> Response:
    publication = await _publication(session, org_slug, slug)
    page = await _page(session, publication, number)
    blocks = [] if page.is_withdrawn else await pages.read_blocks(session, page_id=page.id)
    around = await pages.neighbours(session, publication_id=publication.id, number=number)
    page_path = links.page(org_slug, slug, number)

    def link(other: int | None) -> PageLink | None:
        if other is None:
            return None
        return PageLink(number=other, permalink=links.permalink(org_slug, slug, other))

    body = PublicPage(
        publication=PublicationBrief(
            org=OrganizationBrief(slug=publication.org_slug, name=publication.org_name),
            slug=publication.slug,
            title=publication.title,
        ),
        number=page.number,
        title=page.title,
        date=DateRange(start=page.date_start, end=page.date_end, precision=page.date_precision),
        archived_at=page.archived_at,
        citation=Citation(text=page.citation, public_identifier=page.public_identifier),
        permalink=links.permalink(org_slug, slug, number),
        is_partial=page.is_partial,
        blocks=[_block(block, page_path) for block in blocks],
        erratum=link(page.errata_page_number),
        corrects=link(page.corrects_page_number),
        withdrawn_notice=page.withdrawn_notice if page.is_withdrawn else None,
        download_allowed=publication.download_terms == _DOWNLOAD_ALLOWED,
        public_sha256=page.public_sha256,
        navigation=PageNavigation(
            previous_number=around.previous_number, next_number=around.next_number
        ),
    )
    return cached_json(request, body, publication_ids=[publication.id])


@router.get(
    "/publications/{org_slug}/{slug}/pages/{number}/files/{kind}",
    status_code=302,
    responses={302: {"description": "Redirection vers l'objet public"}, **_NOT_FOUND},
)
async def page_file(
    session: Session,
    bucket: Bucket,
    org_slug: str,
    slug: str,
    number: Number,
    kind: Literal["thumbnail", "light_copy", "public_copy"],
) -> Response:
    publication = await _publication(session, org_slug, slug)
    page = await _page(session, publication, number)
    if kind == "public_copy" and publication.download_terms != _DOWNLOAD_ALLOWED:
        raise NotFoundError()  # API_SPECIFICATION §10.1: only when the download is allowed
    key = {
        "thumbnail": page.thumbnail_key,
        "light_copy": page.light_copy_key,
        "public_copy": page.public_copy_key,
    }[kind]
    if key is None:
        raise NotFoundError()
    return redirect(await bucket.presign(key))


@router.get(
    "/publications/{org_slug}/{slug}/pages/{number}/blocks/{position}/media",
    status_code=302,
    responses={302: {"description": "Redirection vers le média du bloc"}, **_NOT_FOUND},
)
async def block_media(
    session: Session,
    bucket: Bucket,
    org_slug: str,
    slug: str,
    number: Number,
    position: Annotated[int, Path(ge=1, le=2_147_483_647)],
) -> Response:
    """ADR 0075: the media of one block (light copy of an image, cleaned PDF of a PDF block)."""
    publication = await _publication(session, org_slug, slug)
    key = await pages.block_media_key(
        session, publication_id=publication.id, number=number, position=position
    )
    if key is None:
        raise NotFoundError()
    return redirect(await bucket.presign(key))


@router.get(
    "/publications/{org_slug}/{slug}/pages/{number}/positions",
    responses={200: {"content": {_JSON: {}}}, **_NOT_FOUND},
)
async def page_positions(
    request: Request, session: Session, bucket: Bucket, org_slug: str, slug: str, number: Number
) -> Response:
    """The public word positions of the page (highlighting), as the publisher filtered them."""
    publication = await _publication(session, org_slug, slug)
    page = await _page(session, publication, number)
    if page.word_positions_key is None:
        raise NotFoundError()
    data = await bucket.read(page.word_positions_key)
    if data is None:
        raise NotFoundError()
    return cached_bytes(request, data, _JSON, publication_ids=[publication.id])


@router.get(
    "/cite/{org_slug}/{slug}/{number}",
    responses={
        200: {"content": {media: {} for media in CITATION_MEDIA_TYPES.values()}},
        **_NOT_FOUND,
    },
)
async def cite_page(
    request: Request,
    session: Session,
    links: Links,
    org_slug: str,
    slug: str,
    number: Number,
    format: Literal["text", "ris", "bibtex", "csl-json"] = "text",  # the documented name
) -> Response:
    publication = await _publication(session, org_slug, slug)
    page = await _page(session, publication, number)
    cited = CitedPage(
        citation=page.citation,
        public_identifier=page.public_identifier,
        permalink=links.permalink(org_slug, slug, number),
        publication_title=publication.title,
        page_title=page.title,
        organization=publication.org_name,
        number=page.number,
        date_start=page.date_start,
        date_precision=page.date_precision,
        archived_at=page.archived_at,
        language=publication.language,
    )
    body = cite(cited, format).encode("utf-8")
    return cached_bytes(
        request, body, CITATION_MEDIA_TYPES[format], publication_ids=[publication.id]
    )
