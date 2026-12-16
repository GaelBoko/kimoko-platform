"""Endpoints of `storage` (API_SPECIFICATION.md §9.9, API-09). No rule and no rights check here
(CLAUDE.md §7.2): `UploadService` decides with `AccessPolicy`."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import idempotency
from kimoko.core.audit import AuditActor
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.identity.api import (
    access_policy,
    database_sessions,
    idempotency_key,
    required_idempotency_key,
)
from kimoko.modules.ingestion.domain.uploads import UploadPurpose
from kimoko.modules.ingestion.repositories.uploads import UploadRecord
from kimoko.modules.ingestion.schemas import (
    BlockTextOut,
    DerivedFileOut,
    DownloadLinkOut,
    PageTextOut,
    PartUrlOut,
    RecognisedTextOut,
    UploadIn,
    UploadPlanOut,
    UploadStateOut,
)
from kimoko.modules.ingestion.services.reading import PageText, TextReader
from kimoko.modules.ingestion.services.uploads import UploadPlan, UploadService
from kimoko.modules.storage.api import (
    FileDownloads,
    KeyProvider,
    ObjectStore,
    OrganizationKeys,
    file_downloads,
)

router = APIRouter(tags=["uploads"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
Policy = Annotated[AccessPolicy, Depends(access_policy)]
RequiredKey = Annotated[IdempotentRequest, Depends(required_idempotency_key)]
OptionalKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]


def object_store(request: Request) -> ObjectStore:
    store: ObjectStore | None = getattr(request.app.state, "object_store", None)
    if store is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return store


Store = Annotated[ObjectStore, Depends(object_store)]


@router.post(
    "/uploads",
    status_code=201,
    response_model=UploadPlanOut,
    summary="Annoncer un téléversement et obtenir les URL présignées des parts",
    description="`Idempotency-Key` obligatoire. Le type annoncé et la taille sont refusés tout de "
    "suite s'ils ne sont pas permis pour l'usage ; le type réel fait foi à la vérification.",
)
async def create_upload(
    body: UploadIn, policy: Policy, sessions: Sessions, store: Store, key: RequiredKey
) -> JSONResponse:
    def render(plan: UploadPlan) -> StoredResponse:
        return idempotency.render(201, _plan_out(plan))

    respond = IdempotentResponse(key, render)
    plan = await UploadService(sessions, store).announce(
        policy,
        purpose=UploadPurpose(body.purpose),
        filename=body.filename,
        media_type=body.media_type,
        size_bytes=body.size_bytes,
        sha256=body.sha256,
        on_commit=respond,
    )
    return respond.response(plan)


@router.post(
    "/uploads/{upload_id}/parts:refresh",
    response_model=UploadPlanOut,
    summary="Nouvelles URL présignées pour les parts restantes (reprise)",
)
async def refresh_upload_parts(
    upload_id: UUID, policy: Policy, sessions: Sessions, store: Store
) -> UploadPlanOut:
    return _plan_out(await UploadService(sessions, store).refresh(policy, upload_id))


@router.post(
    "/uploads/{upload_id}/complete",
    status_code=202,
    response_model=UploadStateOut,
    summary="Assembler le fichier et lancer sa vérification",
    description="Le serveur vérifie auprès du stockage que toutes les parts sont là (le corps "
    "n'est pas nécessaire). Rejouable : un téléversement déjà complété répond de même.",
)
async def complete_upload(
    request: Request,
    upload_id: UUID,
    policy: Policy,
    sessions: Sessions,
    store: Store,
    key: OptionalKey,
) -> JSONResponse:
    def render(record: UploadRecord) -> StoredResponse:
        location = request.url_for("get_upload", upload_id=str(record.id)).path
        return idempotency.render(202, _state_out(record), {"Location": location})

    respond = IdempotentResponse(key, render)
    record = await UploadService(sessions, store).complete(policy, upload_id, on_commit=respond)
    return respond.response(record)


@router.get(
    "/uploads/{upload_id}",
    response_model=UploadStateOut,
    summary="État de vérification d'un téléversement (réservé à son créateur)",
)
async def get_upload(
    upload_id: UUID, policy: Policy, sessions: Sessions, store: Store
) -> UploadStateOut:
    return _state_out(await UploadService(sessions, store).get(policy, upload_id))


@router.get(
    "/uploads/{upload_id}/download-url",
    response_model=DownloadLinkOut,
    summary="Lien signé de 60 s pour relire son fichier téléversé (uniquement s'il est `clean`)",
    description="Réservé au créateur. `404` tant que l'antivirus n'a pas conclu `clean`. "
    "L'accès à l'original est journalisé (`FILE_ACCESSED`).",
)
async def upload_download_url(
    request: Request, upload_id: UUID, policy: Policy, sessions: Sessions, store: Store
) -> DownloadLinkOut:
    record = await UploadService(sessions, store).get(policy, upload_id)
    if record.file_id is None or record.scan_state.value != "clean":
        raise NotFoundError()
    provider: KeyProvider | None = getattr(request.app.state, "key_provider", None)
    if provider is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    context = policy.context
    async with UnitOfWork(sessions, context.db_scope()) as uow:
        link = await FileDownloads(store, OrganizationKeys(provider)).issue(
            uow,
            AuditActor.of(context),
            record.organization_id,
            record.file_id,
            filename=record.filename,
        )
    return DownloadLinkOut(
        url=str(request.url_for("read_file", token=link.token).path), expires_at=link.expires_at
    )


@router.get(
    "/pages/{page_id}/text",
    response_model=PageTextOut,
    summary="Texte reconnu courant et fichiers dérivés d'une page archivée, par bloc",
    description="Droit de lire la page. `409 PAGE_NOT_ARCHIVED` pour un brouillon, `404` pour une "
    "page retirée. Les fichiers (positions, miniatures, copies légères) se demandent un à un "
    "par `derived-files/{file_id}:download-url`.",
)
async def page_text(page_id: UUID, policy: Policy, sessions: Sessions) -> PageTextOut:
    return _text_out(await TextReader(sessions).read(policy, page_id))


@router.get(
    "/pages/{page_id}/derived-files/{file_id}:download-url",
    response_model=DownloadLinkOut,
    summary="Lien de 60 secondes vers un fichier de positions ou un dérivé de la page",
    description="`404` pour un fichier qui n'est pas de cette page.",
)
async def derived_file_url(
    page_id: UUID, file_id: UUID, request: Request, policy: Policy, sessions: Sessions
) -> DownloadLinkOut:
    downloads = file_downloads(request.app.state)
    link = await TextReader(sessions).download_link(policy, page_id, file_id, downloads)
    return DownloadLinkOut(
        url=str(request.app.url_path_for("read_file", token=link.token)),
        expires_at=link.expires_at,
    )


def _text_out(view: PageText) -> PageTextOut:
    return PageTextOut(
        page_id=view.page_id,
        blocks=[
            BlockTextOut(
                block_id=b.block_id,
                position=b.position,
                type=b.type,
                text=None
                if b.text is None
                else RecognisedTextOut(
                    engine=b.text.engine,
                    engine_version=b.text.engine_version,
                    quality_score=b.text.quality_score,
                    plain_text=b.text.plain_text,
                    layout_file_id=b.text.layout_file_id,
                ),
                derivatives=[
                    DerivedFileOut(
                        file_id=d.file_id,
                        kind=d.kind,
                        media_type=d.media_type,
                        size_bytes=d.size_bytes,
                        engine=d.engine,
                        engine_version=d.engine_version,
                    )
                    for d in b.derivatives
                ],
            )
            for b in view.blocks
        ],
    )


def _plan_out(plan: UploadPlan) -> UploadPlanOut:
    return UploadPlanOut(
        upload_id=plan.upload.id,
        part_size=plan.upload.part_size,
        parts=[PartUrlOut(part_number=p.part_number, url=p.url) for p in plan.parts],
        expires_at=plan.urls_expire_at,
        upload_expires_at=plan.upload.expires_at,
    )


def _state_out(record: UploadRecord) -> UploadStateOut:
    return UploadStateOut(
        upload_id=record.id,
        scan_state=record.scan_state.value,
        file_id=record.file_id,
        media_type=record.announced_media_type,
    )
