"""Endpoints of `documents` (API_SPECIFICATION.md §8.3, §8.4). No rule and no rights check here
(CLAUDE.md §7.2): the services decide with `AccessPolicy`."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import idempotency
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.pagination import CursorCodec, clamp_limit, cursor_codec
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.domain.pages import PageDate
from kimoko.modules.documents.repositories.documents import DocumentRecord
from kimoko.modules.documents.repositories.pages import PageRecord
from kimoko.modules.documents.schemas import (
    DocumentDetailOut,
    DocumentIn,
    DocumentOut,
    DocumentPageOut,
    DocumentPatch,
    DraftOrderIn,
    DraftOrderOut,
    PageCountsOut,
    PageDateModel,
    PageDetailOut,
    PageIn,
    PageListOut,
    PageOut,
    PagePatch,
)
from kimoko.modules.documents.services.documents import (
    SORTS,
    DocumentDetail,
    DocumentService,
    DocumentView,
)
from kimoko.modules.documents.services.pages import PageService, PageView
from kimoko.modules.identity.api import access_policy, database_sessions, idempotency_key

router = APIRouter(tags=["documents"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
Policy = Annotated[AccessPolicy, Depends(access_policy)]
Cursors = Annotated[CursorCodec, Depends(cursor_codec)]
OptionalKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]
IfMatch = Annotated[str | None, Header(alias="If-Match")]


@router.get(
    "/documents",
    response_model=DocumentPageOut,
    summary="Mes documents et documents lisibles de l'organisation",
    description="Les droits sont appliqués dans la requête (INV-4) : un document en construction "
    "n'est listé que pour son auteur et ses invités (R1, DOM-12). `mine=true` : les miens.",
)
async def list_documents(
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    mine: Annotated[bool, Query()] = False,
    state: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    sort: Annotated[str, Query(description=f"Parmi {', '.join(SORTS)}.")] = "updated",
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> DocumentPageOut:
    page = await DocumentService(sessions, cursors).list(
        policy, mine=mine, state=state, q=q, sort=sort, limit=clamp_limit(limit), cursor=cursor
    )
    return DocumentPageOut(items=[_out(r) for r in page.items], next_cursor=page.next_cursor)


@router.post(
    "/documents",
    status_code=201,
    response_model=DocumentOut,
    summary="Créer un document en construction (P1)",
    description="`Idempotency-Key` acceptée. `SLUG_TAKEN` si le slug demandé existe déjà.",
)
async def create_document(
    body: DocumentIn, policy: Policy, sessions: Sessions, cursors: Cursors, key: OptionalKey
) -> JSONResponse:
    def render(view: DocumentView) -> StoredResponse:
        return idempotency.render(201, _out(view.record), {"ETag": view.etag})

    respond = IdempotentResponse(key, render)
    view = await DocumentService(sessions, cursors).create(
        policy, **body.model_dump(), on_commit=respond
    )
    return respond.response(view)


@router.get(
    "/documents/{document_id}",
    response_model=DocumentDetailOut,
    summary="Détail d'un document, compteurs de pages et actions permises",
)
async def get_document(
    document_id: UUID, response: Response, policy: Policy, sessions: Sessions, cursors: Cursors
) -> DocumentDetailOut:
    detail = await DocumentService(sessions, cursors).get(policy, document_id)
    response.headers["ETag"] = detail.etag
    return _detail(detail)


@router.patch(
    "/documents/{document_id}",
    response_model=DocumentDetailOut,
    summary="Modifier un document (If-Match obligatoire)",
    description="Champs envoyés seulement. `428` sans `If-Match`, `412 VERSION_CONFLICT` si la "
    "version a changé, `409 SLUG_FROZEN` après la 1re page archivée, `DOCUMENT_SEALED` si scellé "
    "(seule la visibilité interne change alors).",
)
async def update_document(
    document_id: UUID,
    body: DocumentPatch,
    response: Response,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    if_match: IfMatch = None,
) -> DocumentDetailOut:
    detail = await DocumentService(sessions, cursors).update(
        policy,
        document_id,
        if_match=if_match,
        changes=body.model_dump(exclude_unset=True),
    )
    response.headers["ETag"] = detail.etag
    return _detail(detail)


@router.get(
    "/documents/{document_id}/pages",
    response_model=PageListOut,
    summary="Pages d'un document : archivées par numéro, puis brouillons visibles",
    description="Un brouillon n'est visible que de l'auteur et des invités (R1) ; sur un fonds "
    "institutionnel, aussi de l'archiviste ou de l'administrateur qui l'a créé (ADR 0023).",
)
async def list_pages(
    document_id: UUID,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    state: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> PageListOut:
    listing = await PageService(sessions, cursors).list(
        policy, document_id, state=state, limit=clamp_limit(limit), cursor=cursor
    )
    return PageListOut(items=[_page_out(r) for r in listing.items], next_cursor=listing.next_cursor)


@router.post(
    "/documents/{document_id}/pages",
    status_code=201,
    response_model=PageDetailOut,
    summary="Ajouter une page en construction à la fin (P2)",
    description="`Idempotency-Key` acceptée. `DOCUMENT_SEALED` sur un document scellé.",
)
async def create_page(
    document_id: UUID,
    body: PageIn,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    key: OptionalKey,
) -> JSONResponse:
    def render(view: PageView) -> StoredResponse:
        return idempotency.render(201, _page_detail(view), {"ETag": view.etag})

    respond = IdempotentResponse(key, render)
    view = await PageService(sessions, cursors).create(
        policy,
        document_id,
        title=body.title,
        section_label=body.section_label,
        page_date=_page_date(body.date),
        author_label=body.author_label,
        unsourced_accepted=body.unsourced_accepted,
        on_commit=respond,
    )
    return respond.response(view)


@router.post(
    "/documents/{document_id}/pages:reorder",
    response_model=DraftOrderOut,
    summary="Réordonner les brouillons (H-07)",
    description="Tous les brouillons visibles, dans le nouvel ordre, sinon `REORDER_SET_MISMATCH`.",
)
async def reorder_pages(
    document_id: UUID,
    body: DraftOrderIn,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    key: OptionalKey,
) -> JSONResponse:
    def render(drafts: list[PageRecord]) -> StoredResponse:
        return idempotency.render(200, DraftOrderOut(items=[_page_out(r) for r in drafts]))

    respond = IdempotentResponse(key, render)
    drafts = await PageService(sessions, cursors).reorder(
        policy, document_id, body.draft_page_ids, on_commit=respond
    )
    return respond.response(drafts)


@router.get("/pages/{page_id}", response_model=PageDetailOut, summary="Une page et son ETag")
async def get_page(
    page_id: UUID, response: Response, policy: Policy, sessions: Sessions, cursors: Cursors
) -> PageDetailOut:
    view = await PageService(sessions, cursors).get(policy, page_id)
    response.headers["ETag"] = view.etag
    return _page_detail(view)


@router.patch(
    "/pages/{page_id}",
    response_model=PageDetailOut,
    summary="Modifier une page en construction (If-Match obligatoire)",
    description="`428` sans `If-Match`, `412 VERSION_CONFLICT` si la version a changé, "
    "`409 PAGE_SEALED` sur une page qui n'est plus en construction.",
)
async def update_page(
    page_id: UUID,
    body: PagePatch,
    response: Response,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    if_match: IfMatch = None,
) -> PageDetailOut:
    changes = body.model_dump(exclude_unset=True)
    if "date" in changes:
        changes["date"] = _page_date(body.date)
    view = await PageService(sessions, cursors).update(
        policy, page_id, if_match=if_match, changes=changes
    )
    response.headers["ETag"] = view.etag
    return _page_detail(view)


@router.delete(
    "/pages/{page_id}",
    status_code=204,
    summary="Supprimer une page en construction (If-Match obligatoire)",
)
async def delete_page(
    page_id: UUID,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    if_match: IfMatch = None,
) -> Response:
    await PageService(sessions, cursors).delete(policy, page_id, if_match=if_match)
    return Response(status_code=204)


def _page_date(model: PageDateModel | None) -> PageDate | None:
    return None if model is None else PageDate(model.start, model.end, model.precision)


def _page_out(record: PageRecord) -> PageOut:
    return PageOut.model_validate(
        {
            "id": record.id,
            "document_id": record.document_id,
            "state": record.state,
            "number": record.number,
            "draft_position": record.draft_position,
            "title": record.title,
            "section_label": record.section_label,
            "date": {
                "start": record.page_date_start,
                "end": record.page_date_end,
                "precision": record.date_precision,
            },
            "author_label": record.author_label,
            "unsourced_accepted": record.unsourced_accepted,
            "corrects_page_id": record.corrects_page_id,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
        }
    )


def _page_detail(view: PageView) -> PageDetailOut:
    return PageDetailOut(**_page_out(view.record).model_dump(), can=view.can)


def _out(record: DocumentRecord) -> DocumentOut:
    return DocumentOut(
        id=record.id,
        slug=record.slug,
        title=record.title,
        description=record.description,
        author_id=record.author_id,
        is_institutional=record.is_institutional,
        state=record.state,
        internal_visibility=record.internal_visibility,
        language=record.language,
        category=record.category,
        doc_type=record.doc_type,
        continues_document_id=record.continues_document_id,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _detail(detail: DocumentDetail) -> DocumentDetailOut:
    return DocumentDetailOut(
        **_out(detail.record).model_dump(),
        pages=PageCountsOut(archived=detail.pages.archived, drafts=detail.pages.drafts),
        can=detail.can,
    )
