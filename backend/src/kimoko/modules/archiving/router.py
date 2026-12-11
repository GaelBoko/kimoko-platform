"""Archiving endpoints (API_SPECIFICATION.md §9). No rights rule here: the service reads the draft
with the rights in the query (`404`) then checks `page.archive` (`403`)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from kimoko.core import i18n, idempotency
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.archiving.domain.manifest import MANIFEST_VERSION
from kimoko.modules.archiving.schemas import (
    ArchiveIn,
    ArchivePreviewOut,
    BulkArchiveIn,
    BulkArchiveOut,
    BulkErrorOut,
    BulkResultOut,
    CheckOut,
    CitationOut,
    PageSealOut,
    PreviewFileOut,
    SealOut,
    SignatoryOut,
)
from kimoko.modules.archiving.services.bulk import (
    BulkArchiveService,
    BulkItem,
    BulkResult,
)
from kimoko.modules.archiving.services.preview import (
    ArchivedPage,
    PageArchiveService,
    message_of,
)
from kimoko.modules.identity.api import (
    access_policy,
    database_sessions,
    required_idempotency_key,
)

router = APIRouter(tags=["archiving"])

Policy = Annotated[AccessPolicy, Depends(access_policy)]


def archive_service(request: Request) -> PageArchiveService:
    service: PageArchiveService | None = getattr(request.app.state, "page_archive", None)
    if service is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return service


Service = Annotated[PageArchiveService, Depends(archive_service)]
RequiredKey = Annotated[IdempotentRequest, Depends(required_idempotency_key)]


@router.post(
    "/pages/{page_id}/archive:preview",
    response_model=ArchivePreviewOut,
    summary="Contrôles, aperçu et jeton d'archivage d'une page (P3)",
    description="Aucune écriture métier. `200` même si des contrôles échouent. `archive_token` "
    "seulement si tous les contrôles sont `passed` (INV-11) ; l'aperçu est la représentation "
    "qui sera scellée (R5). `503 PREVIEW_TIMEOUT` au-delà de 10 s.",
)
async def preview_archive(
    page_id: UUID, request: Request, policy: Policy, service: Service
) -> ArchivePreviewOut:
    locale = i18n.negotiate_locale(request.headers.get("accept-language"))
    result = await service.preview(policy, page_id, locale=locale)
    value = result.preview
    link = None
    if value.preview is not None:
        url = str(request.app.url_path_for("read_file", token=value.preview.download_token))
        link = PreviewFileOut(
            pdf_url=url,
            expires_at=value.preview.expires_at,
            sha256=value.preview.sha256,
            page_count=value.preview.page_count,
        )
    return ArchivePreviewOut(
        page_id=value.page_id,
        next_number=value.next_number,
        checks=[
            CheckOut(
                code=c.code,
                outcome=c.outcome.value,
                message=message_of(c, locale),
                block_ids=list(c.block_ids) or None,
            )
            for c in value.checks
        ],
        can_archive=value.can_archive,
        preview=link,
        archive_token=value.archive_token,
        token_expires_at=value.token_expires_at,
        warning_text=i18n.translate("archiving.preview.warning", locale),
    )


@router.post(
    "/pages/{page_id}/archive",
    response_model=PageSealOut,
    summary="Archiver et sceller une page (P3)",
    description="`Idempotency-Key` obligatoire. Le jeton vient de `archive:preview`. "
    "`409 ARCHIVE_TOKEN_INVALID` (signature, expiration, autre page ou autre membre), "
    "`409 ARCHIVE_TOKEN_STALE` (le brouillon a changé depuis l'aperçu), `409 PAGE_SEALED` "
    "(avec la même clé, la réponse initiale est renvoyée), `409 DOCUMENT_SEALED`, "
    "`422 ARCHIVE_CONFIRMATION_REQUIRED`, `422 ARCHIVE_PRECHECK_FAILED`.",
)
async def archive_page(
    page_id: UUID,
    body: ArchiveIn,
    request: Request,
    policy: Policy,
    service: Service,
    key: RequiredKey,
) -> JSONResponse:
    locale = i18n.negotiate_locale(request.headers.get("accept-language"))

    def render(done: ArchivedPage) -> StoredResponse:
        return idempotency.render(200, _archived(done, locale))

    # The stored response is written in the transaction of the sealing: a replay is exact.
    respond = IdempotentResponse(key, render)
    done = await service.archive(
        policy, page_id, archive_token=body.archive_token, confirm=body.confirm, on_commit=respond
    )
    return respond.response(done)


def _archived(done: ArchivedPage, locale: str) -> PageSealOut:
    sealed = done.sealed
    day = sealed.sealed_at.date()
    shown = day.strftime("%d/%m/%Y") if locale == "fr" else day.isoformat()
    return PageSealOut(
        page_id=sealed.page_id,
        state="archived",
        number=sealed.number,
        seal=SealOut(
            sealed_hash=sealed.sealed_hash,
            sealed_hash_short=sealed.sealed_hash[:8],
            archived_at=sealed.sealed_at,
            archived_by=SignatoryOut(
                id=done.signatory_id, display_name=done.signatory_name, orcid=done.signatory_orcid
            ),
            manifest_version=MANIFEST_VERSION,
        ),
        citation=CitationOut(
            text=i18n.translate(
                "archiving.citation",
                locale,
                title=done.document_title,
                number=sealed.number,
                date=shown,
            ),
            public_identifier=None,
        ),
        document_state=done.sealed.document_state,
    )


@router.post(
    "/documents/{document_id}/pages:archive",
    response_model=BulkArchiveOut,
    summary="Archiver plusieurs pages d'un document (H-07)",
    description="`Idempotency-Key` obligatoire ; 1 à 50 pages, dans l'ordre d'affichage. Une "
    "transaction par page ; au premier échec la page est `failed` et les suivantes "
    "`not_attempted`. Refusé en entier : `422 BULK_ORDER_INVALID`, `422 "
    "ARCHIVE_CONFIRMATION_REQUIRED`, `409 DOCUMENT_SEALED`, `403 FORBIDDEN_ACTION` "
    "(`archiving.allow_bulk_archive`), `404`.",
)
async def archive_pages(
    document_id: UUID,
    body: BulkArchiveIn,
    request: Request,
    policy: Policy,
    service: Service,
    key: RequiredKey,
) -> JSONResponse:
    locale = i18n.negotiate_locale(request.headers.get("accept-language"))

    def render(done: tuple[BulkResult, ...]) -> StoredResponse:
        out = BulkArchiveOut(results=[_bulk_result(r, locale) for r in done])
        return idempotency.render(200, out.model_dump(mode="json", exclude_none=True))

    respond = IdempotentResponse(key, render)
    done = await BulkArchiveService(database_sessions(request), service).archive(
        policy,
        document_id,
        [BulkItem(i.page_id, i.archive_token) for i in body.items],
        confirm=body.confirm,
        on_commit=respond,
    )
    return respond.response(done)


def _bulk_result(result: BulkResult, locale: str) -> BulkResultOut:
    error = None
    if result.error is not None:
        error = BulkErrorOut(
            code=result.error.value,
            title=i18n.translate(f"errors.{result.error.value}.title", locale),
        )
    return BulkResultOut(
        page_id=result.page_id,
        outcome=result.outcome,
        number=result.number,
        sealed_hash=result.sealed_hash,
        error=error,
    )
