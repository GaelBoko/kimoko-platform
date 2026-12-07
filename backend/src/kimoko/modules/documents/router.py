"""Endpoints of `documents` (API_SPECIFICATION.md §8.4). No rule and no rights check here
(CLAUDE.md §7.2): `DocumentService` decides with `AccessPolicy`."""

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
from kimoko.modules.documents.repositories.documents import DocumentRecord
from kimoko.modules.documents.schemas import (
    DocumentDetailOut,
    DocumentIn,
    DocumentOut,
    DocumentPageOut,
    DocumentPatch,
    PageCountsOut,
)
from kimoko.modules.documents.services.documents import (
    SORTS,
    DocumentDetail,
    DocumentService,
    DocumentView,
)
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
