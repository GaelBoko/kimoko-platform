"""Endpoints of the self-contained export of a document (E13.4b, ADR 0093; API_SPECIFICATION.md
§8.2, API-06). No rule and no rights check here: `ExportService` decides."""

from __future__ import annotations

from typing import Annotated, cast
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse

from kimoko.core import idempotency
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.action_tokens import ActionTokens
from kimoko.modules.archiving.schemas import ExportLinkOut, ExportOut, ExportStateOut
from kimoko.modules.archiving.services.exports import ExportService, ExportView
from kimoko.modules.identity.api import access_policy, database_sessions, idempotency_key
from kimoko.modules.storage.api import ObjectStore, organization_keys

router = APIRouter(tags=["archiving"])


def export_service(request: Request) -> ExportService:
    state = request.app.state
    tokens: ActionTokens | None = getattr(state, "action_tokens", None)
    store: ObjectStore | None = getattr(state, "object_store", None)
    if tokens is None or store is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return ExportService(
        database_sessions(request), state.policies, tokens, store, organization_keys(state)
    )


Service = Annotated[ExportService, Depends(export_service)]
Policy = Annotated[AccessPolicy, Depends(access_policy)]
OptionalKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]


def _out(request: Request, view: ExportView) -> ExportOut:
    row, link = view.row, None
    if view.link is not None:
        url = str(request.app.url_path_for("download_export", token=view.link.token))
        link = ExportLinkOut(url=url, expires_at=view.link.expires_at)
    return ExportOut(
        id=row.id,
        document_id=row.document_id,
        state=cast("ExportStateOut", row.state),
        requested_at=row.requested_at,
        ready_at=row.ready_at,
        expires_at=row.expires_at,
        size_bytes=row.size_bytes,
        sha256=row.package_sha256,
        error_code=row.error_code,
        download=link,
    )


@router.post(
    "/documents/{document_id}/exports",
    status_code=202,
    response_model=ExportOut,
    summary="Demander l'export autonome d'un document (BagIt)",
    description="Droit `document.export` : l'auteur du document ou l'archiviste. "
    "`Idempotency-Key` acceptée. Le paquet est construit puis vérifié par une tâche : relire "
    "`GET /exports/{id}` (en-tête `Location`) jusqu'à `ready` ou `failed`. `404`, `403`, "
    "`409 NO_ARCHIVED_PAGE`, `409 EXPORT_IN_PROGRESS`.",
)
async def request_export(
    document_id: UUID, request: Request, policy: Policy, service: Service, key: OptionalKey
) -> JSONResponse:
    def render(view: ExportView) -> StoredResponse:
        location = str(request.app.url_path_for("read_export", export_id=str(view.row.id)))
        return idempotency.render(202, _out(request, view), {"Location": location})

    respond = IdempotentResponse(key, render)
    return respond.response(await service.request(policy, document_id, on_commit=respond))


@router.get(
    "/exports/{export_id}",
    response_model=ExportOut,
    summary="État d'un export et lien de téléchargement",
    description="Le demandeur seul ; `404` pour tout autre. `download` est présent quand "
    "l'export est `ready` : un lien signé de 60 secondes, renouvelé à chaque lecture. `failed` "
    "porte `error_code` (`EXPORT_INTEGRITY_FAILED`, `EXPORT_TOO_LARGE`, `EXPORT_TIMED_OUT`, "
    "`FORBIDDEN_ACTION`, `NO_ARCHIVED_PAGE`).",
)
async def read_export(
    export_id: UUID, request: Request, policy: Policy, service: Service
) -> ExportOut:
    return _out(request, await service.read(policy, export_id))


@router.get(
    "/exports/content/{token}",
    summary="Télécharger un export avec un lien signé de 60 secondes",
    description="ZIP déchiffré en flux. Les droits du demandeur et l'état de l'export sont "
    "relus à chaque téléchargement. Lien invalide ou expiré, droit retiré, export expiré ou "
    "révoqué : `404`.",
    response_class=StreamingResponse,
)
async def download_export(token: str, service: Service) -> StreamingResponse:
    found = await service.open(token)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(found.filename, safe='')}",
        "Content-Length": str(found.size_bytes),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    return StreamingResponse(found.chunks, media_type="application/zip", headers=headers)
