"""Endpoints of consents (API_SPECIFICATION.md §8.7). No rule and no rights check here."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import idempotency
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.schemas import (
    ConsentIn,
    ConsentListOut,
    ConsentOut,
    ConsentWithSubjectOut,
)
from kimoko.modules.documents.services.common import UploadedFiles
from kimoko.modules.documents.services.consents import ConsentService, ConsentView
from kimoko.modules.identity.api import access_policy, database_sessions, idempotency_key
from kimoko.modules.provenance.api import NewConsent
from kimoko.modules.storage.api import organization_keys

router = APIRouter(tags=["consents"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
Policy = Annotated[AccessPolicy, Depends(access_policy)]
OptionalKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]


def consent_service(request: Request, sessions: Sessions) -> ConsentService:
    uploads: UploadedFiles = request.app.state.uploaded_files  # set by `build_app`
    return ConsentService(sessions, organization_keys(request.app.state), uploads)


Service = Annotated[ConsentService, Depends(consent_service)]


@router.post(
    "/consents",
    status_code=201,
    response_model=ConsentOut,
    summary="Enregistrer un consentement sur une page ou un bloc",
    description="`Idempotency-Key` acceptée. La réponse ne reprend pas le nom de la personne. "
    "`422 CONSENT_PROOF_REQUIRED`, `FILE_NOT_CLEAN`.",
)
async def record_consent(
    body: ConsentIn, policy: Policy, service: Service, key: OptionalKey
) -> JSONResponse:
    def render(view: ConsentView) -> StoredResponse:
        return idempotency.render(201, consent_out(view))

    respond = IdempotentResponse(key, render)
    view = await service.record(
        policy,
        NewConsent(**body.model_dump(exclude={"page_id", "block_id"})),
        page_id=body.page_id,
        block_id=body.block_id,
        on_commit=respond,
    )
    return respond.response(view)


@router.get(
    "/consents",
    response_model=ConsentListOut,
    summary="Consentements d'une page (et de ses blocs) ou d'un bloc, avec les noms",
    description="`page_id` ou `block_id`. Réservé à `consent.manage`.",
)
async def list_consents(
    policy: Policy,
    service: Service,
    page_id: Annotated[UUID | None, Query()] = None,
    block_id: Annotated[UUID | None, Query()] = None,
) -> ConsentListOut:
    views = await service.list(policy, page_id=page_id, block_id=block_id)
    return ConsentListOut(
        items=[
            ConsentWithSubjectOut(
                **consent_out(v).model_dump(), subject_label=v.subject_label or ""
            )
            for v in views
        ]
    )


@router.post(
    "/consents/{consent_id}/revoke",
    response_model=ConsentOut,
    summary="Révoquer un consentement ; la page n'est pas modifiée",
    description="`409 CONSENT_ALREADY_REVOKED`.",
)
async def revoke_consent(
    consent_id: UUID, policy: Policy, service: Service, key: OptionalKey
) -> JSONResponse:
    def render(view: ConsentView) -> StoredResponse:
        return idempotency.render(200, consent_out(view))

    respond = IdempotentResponse(key, render)
    view = await service.revoke(policy, consent_id, on_commit=respond)
    return respond.response(view)


def consent_out(view: ConsentView) -> ConsentOut:
    record = view.record
    return ConsentOut(
        id=record.id,
        page_id=record.page_id,
        block_id=record.block_id,
        subject_kind=record.subject_kind,
        consent_type=record.consent_type,
        scope=record.scope,
        proof_file_id=record.proof_file_id,
        declared_by=record.declared_by,
        given_at=record.given_at,
        expires_at=record.expires_at,
        revoked_at=record.revoked_at,
        local_contexts_label=record.local_contexts_label,
        created_at=record.created_at,
        valid=view.valid,
    )
