"""Endpoints of `admin` (API_SPECIFICATION.md §8.11, §8.12). No rule and no rights check here
(CLAUDE.md §7.2): `AuditVerificationService` decides with `AccessPolicy`."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import idempotency
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.admin.repositories.verifications import VerificationRecord
from kimoko.modules.admin.schemas import AuditVerificationOut
from kimoko.modules.admin.services.audit_verification import AuditVerificationService
from kimoko.modules.identity.api import (
    access_policy,
    database_sessions,
    idempotency_key,
    platform_access_policy,
)

router = APIRouter(tags=["admin"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
OrganizationPolicy = Annotated[AccessPolicy, Depends(access_policy)]
PlatformPolicy = Annotated[AccessPolicy, Depends(platform_access_policy)]
IdempotencyKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]

_ACCEPTED = "Vérification acceptée ; le rapport (`pending`) est à suivre à l'adresse `Location`."


@router.post(
    "/audit:verify",
    status_code=202,
    response_model=AuditVerificationOut,
    summary="Vérifier la chaîne du journal de l'organisation active",
    description=_ACCEPTED,
)
async def verify_organization_chain(
    request: Request, policy: OrganizationPolicy, sessions: Sessions, key: IdempotencyKey
) -> JSONResponse:
    respond = _accepted(request, key, "get_organization_audit_verification")
    report = await AuditVerificationService(sessions).request(policy, on_commit=respond)
    return respond.response(report)


@router.get(
    "/audit/verifications/{verification_id}",
    summary="Rapport d'une vérification de la chaîne de l'organisation active",
)
async def get_organization_audit_verification(
    verification_id: UUID, policy: OrganizationPolicy, sessions: Sessions
) -> AuditVerificationOut:
    return _out(await AuditVerificationService(sessions).get(policy, verification_id))


@router.post(
    "/platform/audit:verify",
    status_code=202,
    response_model=AuditVerificationOut,
    summary="Vérifier la chaîne technique `platform`",
    description=_ACCEPTED + " Contexte de plateforme : sans `X-Organization-Id`.",
)
async def verify_platform_chain(
    request: Request, policy: PlatformPolicy, sessions: Sessions, key: IdempotencyKey
) -> JSONResponse:
    respond = _accepted(request, key, "get_platform_audit_verification")
    report = await AuditVerificationService(sessions).request(policy, on_commit=respond)
    return respond.response(report)


@router.get(
    "/platform/audit/verifications/{verification_id}",
    summary="Rapport d'une vérification de la chaîne `platform`",
)
async def get_platform_audit_verification(
    verification_id: UUID, policy: PlatformPolicy, sessions: Sessions
) -> AuditVerificationOut:
    return _out(await AuditVerificationService(sessions).get(policy, verification_id))


def _accepted(
    request: Request, key: IdempotentRequest | None, report_route: str
) -> IdempotentResponse[VerificationRecord]:
    """`202` with the report and `Location`, stored with the action when a key is given."""

    def render(report: VerificationRecord) -> StoredResponse:
        location = request.url_for(report_route, verification_id=str(report.id)).path
        return idempotency.render(202, _out(report), {"Location": location})

    return IdempotentResponse(key, render)


def _out(report: VerificationRecord) -> AuditVerificationOut:
    chain: Literal["organization", "platform"] = (
        "platform" if report.organization_id is None else "organization"
    )
    return AuditVerificationOut.model_validate(
        {
            "id": report.id,
            "chain": chain,
            "kind": report.kind,
            "state": report.state,
            "requested_by": report.requested_by,
            "requested_at": report.requested_at,
            "completed_at": report.completed_at,
            "result": report.result,
            "entries_checked": report.entries_checked,
            "last_seq": report.last_seq,
            "broken_seq": report.broken_seq,
            "reason": report.reason,
        }
    )
