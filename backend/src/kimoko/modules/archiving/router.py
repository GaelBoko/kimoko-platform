"""Archiving endpoints (API_SPECIFICATION.md §9). No rights rule here: the service reads the draft
with the rights in the query (`404`) then checks `page.archive` (`403`). The seal of a page is for
whoever reads the page."""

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
    IntegrityOut,
    PageSealOut,
    PreviewFileOut,
    SealRecordOut,
    SealVerificationAcceptedOut,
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
from kimoko.modules.archiving.services.verification import (
    SealVerification,
    VerificationRequest,
    request_verification,
)
from kimoko.modules.documents.api import PageSeal, citation_out, seal_out
from kimoko.modules.identity.api import (
    access_policy,
    database_sessions,
    idempotency_key,
    required_idempotency_key,
)
from kimoko.modules.storage.api import KeyProvider, ObjectStore

router = APIRouter(tags=["archiving"])

Policy = Annotated[AccessPolicy, Depends(access_policy)]


def archive_service(request: Request) -> PageArchiveService:
    service: PageArchiveService | None = getattr(request.app.state, "page_archive", None)
    if service is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return service


Service = Annotated[PageArchiveService, Depends(archive_service)]
RequiredKey = Annotated[IdempotentRequest, Depends(required_idempotency_key)]
AcceptedKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]


def seal_verification(request: Request) -> SealVerification:
    store: ObjectStore | None = getattr(request.app.state, "object_store", None)
    provider: KeyProvider | None = getattr(request.app.state, "key_provider", None)
    if store is None or provider is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return SealVerification(store, provider)


Verification = Annotated[SealVerification, Depends(seal_verification)]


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
    shown = PageSeal(
        sealed.sealed_hash,
        sealed.sealed_at,
        done.signatory_id,
        done.signatory_name,
        done.signatory_orcid,
        MANIFEST_VERSION,
    )
    return PageSealOut(
        page_id=sealed.page_id,
        state="archived",
        number=sealed.number,
        seal=seal_out(shown),
        citation=citation_out(
            shown, title=done.document_title, number=sealed.number, locale=locale
        ),
        document_state=sealed.document_state,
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


@router.get(
    "/pages/{page_id}/seal",
    response_model=SealRecordOut,
    summary="Sceau d'une page archivée : manifeste, empreinte, dernière vérification",
    description="Droit `document.read`. `integrity.outcome` : `ok`, `failed`, `error` (la "
    "vérification n'a pas pu aboutir) ou `never_checked` ; seul `ok` est un succès. `manifest` "
    "est `null` si l'objet conservé n'est pas celui qui a été scellé. `404`, "
    "`409 PAGE_NOT_ARCHIVED`.",
)
async def read_seal(
    page_id: UUID, request: Request, policy: Policy, verification: Verification
) -> SealRecordOut:
    found = await verification.read(database_sessions(request), policy, page_id)
    return SealRecordOut(
        page_id=found.page_id,
        sealed_hash=found.sealed_hash,
        manifest_version=found.manifest_version,
        manifest=found.manifest,
        integrity=IntegrityOut(
            outcome=found.integrity.outcome, checked_at=found.integrity.checked_at
        ),
    )


@router.post(
    "/pages/{page_id}/seal:verify",
    status_code=202,
    response_model=SealVerificationAcceptedOut,
    summary="Demander la vérification du sceau d'une page",
    description="Droit `document.read`, `Idempotency-Key` acceptée. Les empreintes sont "
    "recalculées par une tâche : relire `GET /pages/{id}/seal` (en-tête `Location`) jusqu'à ce "
    "que `integrity.checked_at` atteigne `requested_at`. `404`, `409 PAGE_NOT_ARCHIVED`.",
)
async def verify_seal(
    page_id: UUID, request: Request, policy: Policy, key: AcceptedKey
) -> JSONResponse:
    def render(asked: VerificationRequest) -> StoredResponse:
        location = str(request.app.url_path_for("read_seal", page_id=str(asked.page_id)))
        body = SealVerificationAcceptedOut(page_id=asked.page_id, requested_at=asked.requested_at)
        return idempotency.render(202, body, {"Location": location})

    respond = IdempotentResponse(key, render)
    asked = await request_verification(
        database_sessions(request), policy, page_id, on_commit=respond
    )
    return respond.response(asked)
