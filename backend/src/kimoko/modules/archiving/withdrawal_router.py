"""Endpoints of the exceptional withdrawal of a page (H-02; API_SPECIFICATION.md §8.4, §9.13;
E12.4a). No rule and no rights check here: `PageWithdrawalService` decides.
The second approval executes the withdrawal (E12.4b, ADR 0089): the request is then `executed`."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import idempotency
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.pagination import CursorCodec, clamp_limit, cursor_codec
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.archiving.domain.withdrawal import Seat, WithdrawalReason
from kimoko.modules.archiving.schemas import (
    WithdrawalApprovalOut,
    WithdrawalApprovalsOut,
    WithdrawalCanOut,
    WithdrawalListOut,
    WithdrawalOut,
    WithdrawalRequestIn,
)
from kimoko.modules.archiving.services.withdrawal import PageWithdrawalService, WithdrawalView
from kimoko.modules.identity.api import (
    access_policy,
    database_sessions,
    idempotency_key,
    required_idempotency_key,
)

router = APIRouter(tags=["archiving"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
Policy = Annotated[AccessPolicy, Depends(access_policy)]
Cursors = Annotated[CursorCodec, Depends(cursor_codec)]
RequiredKey = Annotated[IdempotentRequest, Depends(required_idempotency_key)]
OptionalKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]
StateFilter = Literal["open", "awaiting_approvals", "approved", "executed", "cancelled"]


def _out(view: WithdrawalView) -> WithdrawalOut:
    def approval(seat: Seat) -> WithdrawalApprovalOut | None:
        found = view.approvals.get(seat)
        return None if found is None else WithdrawalApprovalOut(id=found.user_id, at=found.at)

    return WithdrawalOut(
        id=view.id,
        page_id=view.page_id,
        state=view.state.value,
        reason_code=WithdrawalReason(view.reason_code).value,
        reason_text=view.reason_text,
        public_notice=view.public_notice,
        crypto_shred=view.crypto_shred,
        requested_by=view.requested_by,
        requested_at=view.requested_at,
        approvals=WithdrawalApprovalsOut(
            org_admin=approval(Seat.ORG_ADMIN), archivist=approval(Seat.ARCHIVIST)
        ),
        executed_at=view.executed_at,
        cancelled_at=view.cancelled_at,
        can=WithdrawalCanOut(approve=view.can_approve, cancel=view.can_cancel),
    )


@router.post(
    "/pages/{page_id}/withdrawal-requests",
    status_code=201,
    response_model=WithdrawalOut,
    summary="Demander le retrait exceptionnel d'une page archivée (H-02)",
    description="`Idempotency-Key` acceptée. L'auteur de la page, l'archiviste ou "
    "l'administrateur ; sinon `404`. `409 PAGE_NOT_ARCHIVED`, `409 WITHDRAWAL_ALREADY_OPEN`, "
    "`422 VALIDATION_ERROR` (textes de 10 à 2000 et 10 à 500 caractères ; `crypto_shred` "
    "seulement pour `legal_obligation` et `personal_data`). La page n'est pas touchée.",
)
async def request_withdrawal(
    page_id: UUID, body: WithdrawalRequestIn, policy: Policy, sessions: Sessions, key: OptionalKey
) -> JSONResponse:
    def render(view: WithdrawalView) -> StoredResponse:
        return idempotency.render(201, _out(view))

    respond = IdempotentResponse(key, render)
    view = await PageWithdrawalService(sessions).request(
        policy,
        page_id,
        reason_code=WithdrawalReason(body.reason_code),
        reason_text=body.reason_text,
        public_notice=body.public_notice,
        crypto_shred=body.crypto_shred,
        on_commit=respond,
    )
    return respond.response(view)


@router.get(
    "/withdrawal-requests",
    response_model=WithdrawalListOut,
    summary="Demandes de retrait",
    description="Toutes les demandes de l'organisation pour l'archiviste et l'administrateur, "
    "les siennes pour un autre membre ; les plus récentes d'abord. `state=open` : en attente "
    "d'approbation ou approuvées, pas encore exécutées.",
)
async def list_withdrawals(
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    state: Annotated[StateFilter | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> WithdrawalListOut:
    page = await PageWithdrawalService(sessions, cursors).list(
        policy, state=state, limit=clamp_limit(limit), cursor=cursor
    )
    return WithdrawalListOut(items=[_out(v) for v in page.items], next_cursor=page.next_cursor)


@router.get(
    "/withdrawal-requests/{withdrawal_id}",
    response_model=WithdrawalOut,
    summary="Détail d'une demande de retrait",
    description="Pour l'archiviste, l'administrateur et le demandeur ; sinon `404`. "
    "Jamais le contenu de la page.",
)
async def read_withdrawal(withdrawal_id: UUID, policy: Policy, sessions: Sessions) -> WithdrawalOut:
    return _out(await PageWithdrawalService(sessions).get(policy, withdrawal_id))


@router.post(
    "/withdrawal-requests/{withdrawal_id}/approve",
    response_model=WithdrawalOut,
    summary="Approuver une demande de retrait (double validation)",
    description="`Idempotency-Key` obligatoire. Un siège par approbateur : administrateur "
    "puis archiviste ; deux personnes différentes. Le demandeur n'approuve que si personne "
    "d'autre n'a le rôle du siège. `403 WITHDRAWAL_APPROVAL_INVALID`, `409 "
    "WITHDRAWAL_ALREADY_EXECUTED`. La seconde approbation exécute le retrait dans la même "
    "transaction : la page passe à `withdrawn` (numéro conservé, contenu en quarantaine), la "
    "demande à `executed`.",
)
async def approve_withdrawal(
    withdrawal_id: UUID, policy: Policy, sessions: Sessions, key: RequiredKey
) -> JSONResponse:
    def render(view: WithdrawalView) -> StoredResponse:
        return idempotency.render(200, _out(view))

    respond = IdempotentResponse(key, render)
    view = await PageWithdrawalService(sessions).approve(policy, withdrawal_id, on_commit=respond)
    return respond.response(view)


@router.post(
    "/withdrawal-requests/{withdrawal_id}/cancel",
    response_model=WithdrawalOut,
    summary="Annuler une demande de retrait",
    description="`Idempotency-Key` acceptée. Le demandeur ou l'administrateur, tant que le "
    "retrait n'est pas exécuté (`409 WITHDRAWAL_ALREADY_EXECUTED`). Une demande déjà annulée "
    "est renvoyée telle quelle.",
)
async def cancel_withdrawal(
    withdrawal_id: UUID, policy: Policy, sessions: Sessions, key: OptionalKey
) -> JSONResponse:
    def render(view: WithdrawalView) -> StoredResponse:
        return idempotency.render(200, _out(view))

    respond = IdempotentResponse(key, render)
    view = await PageWithdrawalService(sessions).cancel(policy, withdrawal_id, on_commit=respond)
    return respond.response(view)
