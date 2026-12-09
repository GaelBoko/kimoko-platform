"""Endpoints of guest contributors (API_SPECIFICATION.md §8.4). No rule and no rights check."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import idempotency
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.schemas import GuestIn, GuestListOut, GuestOut
from kimoko.modules.documents.services.guests import GuestService, GuestView
from kimoko.modules.identity.api import access_policy, database_sessions, idempotency_key

router = APIRouter(tags=["documents"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
Policy = Annotated[AccessPolicy, Depends(access_policy)]
OptionalKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]


@router.get(
    "/documents/{document_id}/members",
    response_model=GuestListOut,
    summary="Contributeurs invités d'un document",
    description="Auteur, ou administrateur d'organisation qui lit le document.",
)
async def list_guests(document_id: UUID, policy: Policy, sessions: Sessions) -> GuestListOut:
    views = await GuestService(sessions).list(policy, document_id)
    return GuestListOut(items=[_out(v) for v in views])


@router.post(
    "/documents/{document_id}/members",
    status_code=201,
    response_model=GuestOut,
    summary="Inviter un membre de l'organisation à contribuer (H-08)",
    description="`Idempotency-Key` acceptée. `422` `UNKNOWN_MEMBER`, `CANNOT_INVITE`, "
    "`ALREADY_INVITED` ; `409 DOCUMENT_SEALED`.",
)
async def invite_guest(
    document_id: UUID, body: GuestIn, policy: Policy, sessions: Sessions, key: OptionalKey
) -> JSONResponse:
    def render(view: GuestView) -> StoredResponse:
        return idempotency.render(201, _out(view))

    respond = IdempotentResponse(key, render)
    view = await GuestService(sessions).invite(
        policy, document_id, user_id=body.user_id, email=body.email, on_commit=respond
    )
    return respond.response(view)


@router.delete(
    "/documents/{document_id}/members/{user_id}",
    status_code=204,
    summary="Retirer un contributeur : il perd l'accès immédiatement",
)
async def revoke_guest(
    document_id: UUID, user_id: UUID, policy: Policy, sessions: Sessions
) -> Response:
    await GuestService(sessions).revoke(policy, document_id, user_id)
    return Response(status_code=204)


def _out(view: GuestView) -> GuestOut:
    record = view.record
    return GuestOut(
        user_id=record.user_id,
        display_name=view.display_name,
        invited_by=record.invited_by,
        invited_at=record.invited_at,
    )
