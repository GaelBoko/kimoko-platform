"""Endpoints of `admin` (API_SPECIFICATION.md §8.11, §8.12). No rule and no rights check here
(CLAUDE.md §7.2): `AuditVerificationService` decides with `AccessPolicy`."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import idempotency
from kimoko.core.audit import AuditFilters
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.pagination import CursorCodec, clamp_limit, cursor_codec
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.admin.domain.processing_register import Activity
from kimoko.modules.admin.repositories.verifications import VerificationRecord
from kimoko.modules.admin.schemas import (
    AuditEntryOut,
    AuditJournalOut,
    AuditVerificationOut,
    FixityCheckOut,
    FixityCopyCoverageOut,
    FixityCoverageOut,
    FixityReportOut,
    OrganizationAnomaliesOut,
    OrganizationMetricsOut,
    PlatformAnomaliesOut,
    PlatformMetricsOut,
    ProcessingActivityOut,
    ProcessingRegisterIn,
    ProcessingRegisterOut,
)
from kimoko.modules.admin.services.audit_journal import AuditJournalService
from kimoko.modules.admin.services.audit_verification import AuditVerificationService
from kimoko.modules.admin.services.fixity_reports import COVERAGE_DAYS, FixityReportService
from kimoko.modules.admin.services.processing_register import (
    ProcessingRegisterService,
    RegisterView,
)
from kimoko.modules.admin.services.supervision import PlatformSupervisionService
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

Cursors = Annotated[CursorCodec, Depends(cursor_codec)]
IfMatch = Annotated[str | None, Header(alias="If-Match")]

_ACCEPTED = "Vérification acceptée ; le rapport (`pending`) est à suivre à l'adresse `Location`."

_Name = Query(max_length=64, pattern="^[a-z][a-z0-9_]*$")
_Operation = Query(max_length=64, pattern="^[A-Z][A-Z0-9_]*$")


@router.get(
    "/audit",
    summary="Journal d'audit de l'organisation active",
    description="Réservé à `org_admin` avec second facteur. Entrées de la plus récente à la plus "
    "ancienne (`seq` décroissant), par curseur lié aux filtres ; aucun total. Période : `from` "
    "inclus, `to` exclu, avec fuseau, sinon `422`. Identifiants, codes et états seulement : "
    "aucun contenu documentaire, aucune donnée personnelle.",
)
async def get_audit_journal(
    policy: OrganizationPolicy,
    sessions: Sessions,
    cursors: Cursors,
    object_type: Annotated[str | None, _Name] = None,
    object_id: Annotated[UUID | None, Query()] = None,
    operation: Annotated[str | None, _Operation] = None,
    actor_id: Annotated[UUID | None, Query()] = None,
    from_: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    to: Annotated[AwareDatetime | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> AuditJournalOut:
    filters = AuditFilters(object_type, object_id, operation, actor_id, from_, to)
    page = await AuditJournalService(sessions, cursors).list(
        policy, filters, limit=clamp_limit(limit), cursor=cursor
    )
    return AuditJournalOut(
        items=[
            AuditEntryOut.model_validate(
                {
                    "id": entry.id,
                    "seq": entry.record.seq,
                    "occurred_at": entry.record.occurred_at,
                    "operation": entry.record.operation,
                    "object_type": entry.record.object_type,
                    "object_id": entry.record.object_id,
                    "actor_id": entry.record.actor_id,
                    "actor_role": entry.record.actor_role,
                    "actor_system": entry.record.actor_system,
                    "details": entry.record.details,
                }
            )
            for entry in page.items
        ],
        next_cursor=page.next_cursor,
    )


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


_PLATFORM = " Contexte de plateforme : sans `X-Organization-Id` ; second facteur exigé."


@router.get(
    "/platform/anomalies",
    summary="Anomalies de chaque organisation, sans contenu",
    description="Réservé à `central_supervisor`. Des nombres par organisation seulement : "
    "contrôles `failed` et `uncertain` et échecs d'intégrité depuis `since`, signalements "
    "ouverts. `since` : 30 jours par défaut, au plus un an, avec fuseau, sinon `422`." + _PLATFORM,
)
async def get_platform_anomalies(
    policy: PlatformPolicy,
    sessions: Sessions,
    since: Annotated[datetime | None, Query(description="Début de la fenêtre (ISO 8601).")] = None,
) -> PlatformAnomaliesOut:
    view = await PlatformSupervisionService(sessions).anomalies(policy, since)
    return PlatformAnomaliesOut(
        since=view.since,
        items=[
            OrganizationAnomaliesOut(
                organization_id=item.organization.id,
                slug=item.organization.slug,
                name=item.organization.name,
                is_canary=item.organization.is_canary,
                checks_failed=item.counts.checks_failed,
                checks_uncertain=item.counts.checks_uncertain,
                reports_open=item.counts.reports_open,
                fixity_failures=item.counts.fixity_failures,
            )
            for item in view.items
        ],
    )


@router.get(
    "/platform/metrics",
    summary="Critères du pilote de chaque organisation, sans contenu",
    description="`central_supervisor` et `platform_operator`. Pages archivées et membres actifs "
    "(adhésions non révoquées de comptes non désactivés) par organisation." + _PLATFORM,
)
async def get_platform_metrics(policy: PlatformPolicy, sessions: Sessions) -> PlatformMetricsOut:
    items = await PlatformSupervisionService(sessions).metrics(policy)
    return PlatformMetricsOut(
        items=[
            OrganizationMetricsOut(
                organization_id=item.organization.id,
                slug=item.organization.slug,
                name=item.organization.name,
                is_canary=item.organization.is_canary,
                archived_pages=item.counts.archived_pages,
                active_members=item.counts.active_members,
            )
            for item in items
        ]
    )


@router.get(
    "/admin/fixity-reports",
    summary="Rapport d'intégrité des copies d'archive de l'organisation active",
    description="Contrôles de `fixity_check`, du plus récent au plus ancien (curseur), et "
    "couverture à 30 jours par copie. Réservé à `archivist` et `org_admin`. Identifiants, copie, "
    "date et résultat seulement : aucun contenu. Seul `ok` est un succès (INV-11).",
)
async def get_fixity_reports(
    policy: OrganizationPolicy,
    sessions: Sessions,
    cursors: Cursors,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    outcome: Annotated[
        Literal["ok", "mismatch", "missing", "unreadable", "error"] | None, Query()
    ] = None,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> FixityReportOut:
    report = await FixityReportService(sessions, cursors).report(
        policy, since=from_, outcome=outcome, limit=clamp_limit(limit), cursor=cursor
    )
    return FixityReportOut.model_validate(
        {
            "items": [FixityCheckOut.model_validate(r, from_attributes=True) for r in report.items],
            "next_cursor": report.next_cursor,
            "coverage": FixityCoverageOut(
                window_days=COVERAGE_DAYS,
                archive_files=report.archive_files,
                copies=[
                    FixityCopyCoverageOut.model_validate(c, from_attributes=True)
                    for c in report.copies
                ],
            ),
        }
    )


@router.get(
    "/admin/processing-register",
    summary="Registre des traitements de l'organisation active",
    description="Réservé à `org_admin` avec second facteur. En-tête `ETag` : version du registre.",
)
async def get_processing_register(
    response: Response, policy: OrganizationPolicy, sessions: Sessions
) -> ProcessingRegisterOut:
    view = await ProcessingRegisterService(sessions).get(policy)
    response.headers["ETag"] = view.etag
    return _register_out(view)


@router.put(
    "/admin/processing-register",
    summary="Remplacer le registre des traitements (If-Match obligatoire)",
    description="Remplace tout le registre : lignes ajoutées, modifiées ou supprimées en une "
    "transaction. `428` sans `If-Match`, `412 VERSION_CONFLICT` si le registre a changé, "
    "`422 VALIDATION_ERROR` (texte vide, aucune catégorie, nom en double). Le journal ne "
    "contient que des nombres.",
)
async def replace_processing_register(
    body: ProcessingRegisterIn,
    response: Response,
    policy: OrganizationPolicy,
    sessions: Sessions,
    if_match: IfMatch = None,
) -> ProcessingRegisterOut:
    activities = [
        Activity(i.name, i.purpose, i.legal_basis, tuple(i.data_categories), i.retention)
        for i in body.items
    ]
    view = await ProcessingRegisterService(sessions).replace(policy, activities, if_match=if_match)
    response.headers["ETag"] = view.etag
    return _register_out(view)


def _register_out(view: RegisterView) -> ProcessingRegisterOut:
    return ProcessingRegisterOut(
        items=[
            ProcessingActivityOut(
                id=row.id,
                name=row.activity.name,
                purpose=row.activity.purpose,
                legal_basis=row.activity.legal_basis,
                data_categories=list(row.activity.data_categories),
                retention=row.activity.retention,
                updated_at=row.updated_at,
                updated_by=row.updated_by,
            )
            for row in view.items
        ]
    )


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
