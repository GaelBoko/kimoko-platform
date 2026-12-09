"""Endpoints of sources and of the trust of blocks (API_SPECIFICATION.md §8.3, §8.7, §9.12).
No rule and no rights check here."""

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
from kimoko.modules.documents.schemas import (
    ArchivedPageOut,
    BlockSourceIn,
    BlockSourceOut,
    SourceIn,
    SourceListOut,
    SourceOut,
    SourceTypeIn,
    StatusChangeOut,
    TrustChangeIn,
    TrustChangeOut,
    TrustHistoryOut,
    TrustOut,
)
from kimoko.modules.documents.services.sources import (
    LinkedView,
    SourceService,
    SourceView,
    WrittenLink,
)
from kimoko.modules.documents.services.trust import TrustChange, TrustService
from kimoko.modules.identity.api import access_policy, database_sessions, idempotency_key
from kimoko.modules.provenance.api import NewSource

router = APIRouter(tags=["sources"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
Policy = Annotated[AccessPolicy, Depends(access_policy)]
Cursors = Annotated[CursorCodec, Depends(cursor_codec)]
OptionalKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]
IfMatch = Annotated[str | None, Header(alias="If-Match")]


@router.get(
    "/sources",
    response_model=SourceListOut,
    summary="Rechercher une source",
    description="Les sources créées par l'appelant et celles citées par un bloc qu'il lit "
    "(H-34, ADR 0024). Les plus récentes d'abord.",
)
async def list_sources(
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    q: Annotated[str | None, Query(max_length=200)] = None,
    source_type: Annotated[str | None, Query(alias="type")] = None,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> SourceListOut:
    listing = await SourceService(sessions, cursors).search(
        policy, q=q, source_type=source_type, limit=clamp_limit(limit), cursor=cursor
    )
    return SourceListOut(
        items=[source_out(v) for v in listing.items], next_cursor=listing.next_cursor
    )


@router.post(
    "/sources",
    status_code=201,
    response_model=SourceOut,
    summary="Créer une source",
    description="`Idempotency-Key` acceptée. `SOURCE_PAGE_NOT_ARCHIVED` si la page visée n'est "
    "pas archivée.",
)
async def create_source(
    body: SourceIn, policy: Policy, sessions: Sessions, cursors: Cursors, key: OptionalKey
) -> JSONResponse:
    def render(view: SourceView) -> StoredResponse:
        return idempotency.render(201, source_out(view))

    respond = IdempotentResponse(key, render)
    view = await SourceService(sessions, cursors).create(
        policy, NewSource(**body.model_dump()), on_commit=respond
    )
    return respond.response(view)


@router.get("/sources/{source_id}", response_model=SourceOut, summary="Une source")
async def get_source(
    source_id: UUID, policy: Policy, sessions: Sessions, cursors: Cursors
) -> SourceOut:
    return source_out(await SourceService(sessions, cursors).get(policy, source_id))


@router.post(
    "/sources/{source_id}/confirm-type",
    response_model=SourceOut,
    summary="Confirmer ou corriger le type d'une source (archiviste)",
)
async def confirm_source_type(
    source_id: UUID,
    body: SourceTypeIn,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    key: OptionalKey,
) -> JSONResponse:
    def render(view: SourceView) -> StoredResponse:
        return idempotency.render(200, source_out(view))

    respond = IdempotentResponse(key, render)
    view = await SourceService(sessions, cursors).confirm_type(
        policy, source_id, body.source_type, on_commit=respond
    )
    return respond.response(view)


@router.post(
    "/blocks/{block_id}/sources",
    status_code=201,
    response_model=BlockSourceOut,
    summary="Citer une source dans un bloc d'une page en construction (If-Match de la page)",
    description="`Idempotency-Key` acceptée. L'`ETag` renvoyé est celui de la page.",
)
async def add_block_source(
    block_id: UUID,
    body: BlockSourceIn,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    key: OptionalKey,
    if_match: IfMatch = None,
) -> JSONResponse:
    def render(written: WrittenLink) -> StoredResponse:
        return idempotency.render(201, linked_out(written.link), {"ETag": written.etag})

    respond = IdempotentResponse(key, render)
    written = await SourceService(sessions, cursors).link(
        policy,
        block_id,
        source_id=body.source_id,
        source=None if body.source is None else NewSource(**body.source.model_dump()),
        locator=body.locator,
        if_match=if_match,
        on_commit=respond,
    )
    return respond.response(written)


@router.delete(
    "/blocks/{block_id}/sources/{source_id}",
    status_code=204,
    summary="Retirer une source d'un bloc (If-Match de la page) ; la source reste",
)
async def remove_block_source(
    block_id: UUID,
    source_id: UUID,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    if_match: IfMatch = None,
) -> Response:
    etag = await SourceService(sessions, cursors).unlink(
        policy, block_id, source_id, if_match=if_match
    )
    return Response(status_code=204, headers={"ETag": etag})


@router.post(
    "/blocks/{block_id}/trust",
    response_model=TrustChangeOut,
    summary="Changer le statut ou le niveau de validation d'un bloc, avec une raison",
    description="Aussi après archivage. `403 VALIDATION_TRANSITION_FORBIDDEN`, "
    "`AI_CANNOT_VALIDATE`, `422 DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE`.",
)
async def change_trust(
    block_id: UUID,
    body: TrustChangeIn,
    policy: Policy,
    sessions: Sessions,
    key: OptionalKey,
) -> JSONResponse:
    def render(change: TrustChange) -> StoredResponse:
        return idempotency.render(
            200,
            TrustChangeOut(
                block_id=change.block.id,
                trust=TrustOut.model_validate(change.block, from_attributes=True),
                status_change_ids=change.status_change_ids,
            ),
        )

    respond = IdempotentResponse(key, render)
    change = await TrustService(sessions).change(
        policy, block_id, **body.model_dump(), on_commit=respond
    )
    return respond.response(change)


@router.get(
    "/blocks/{block_id}/trust-history",
    response_model=TrustHistoryOut,
    summary="Historique du statut et de la validation d'un bloc, le plus récent d'abord",
)
async def trust_history(block_id: UUID, policy: Policy, sessions: Sessions) -> TrustHistoryOut:
    items = await TrustService(sessions).history(policy, block_id)
    return TrustHistoryOut(
        items=[StatusChangeOut.model_validate(i, from_attributes=True) for i in items]
    )


def source_out(view: SourceView) -> SourceOut:
    record, page = view.record, view.archived_page
    return SourceOut(
        id=record.id,
        source_type=record.source_type,
        type_confirmed=record.type_confirmed,
        reference_text=record.reference_text,
        url=record.url,
        csl_json=record.csl_json,
        archived_page=None
        if page is None
        else ArchivedPageOut(document_id=page.document_id, number=page.number),
        archived_page_hidden=view.archived_page_hidden,
        author_identified=record.author_identified,
        date_known=record.date_known,
    )


def linked_out(view: LinkedView) -> BlockSourceOut:
    return BlockSourceOut(**source_out(view.source).model_dump(), locator=view.locator)
