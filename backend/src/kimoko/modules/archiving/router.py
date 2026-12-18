"""Archiving endpoints (API_SPECIFICATION.md §9). No rights rule here: the service reads the draft
with the rights in the query (`404`) then checks `page.archive` (`403`). The seal of a page is for
whoever reads the page."""

from __future__ import annotations

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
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
    DocumentSealIn,
    DocumentSealOut,
    ImportAcceptedOut,
    ImportAcceptIn,
    ImportCreateIn,
    ImportFileLinkOut,
    ImportOut,
    ImportPageOut,
    ImportPagePatch,
    ImportPagesOut,
    IntegrityOut,
    PageSealOut,
    PreviewFileOut,
    SealedByOut,
    SealRecordOut,
    SealVerificationAcceptedOut,
)
from kimoko.modules.archiving.services.bulk import (
    BulkArchiveService,
    BulkItem,
    BulkResult,
)
from kimoko.modules.archiving.services.document_seal import DocumentSealService, SealedDocument
from kimoko.modules.archiving.services.imports import (
    ImportPageView,
    ImportService,
    ImportView,
    NewDocument,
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
from kimoko.modules.documents.api import (
    PageDate,
    PageSeal,
    UploadedFiles,
    citation_out,
    seal_out,
)
from kimoko.modules.identity.api import (
    access_policy,
    database_sessions,
    idempotency_key,
    required_idempotency_key,
)
from kimoko.modules.storage.api import KeyProvider, ObjectStore, file_downloads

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


# --- Import (E7.3a, API-10) ---------------------------------------------------------------


def import_service(request: Request) -> ImportService:
    uploads = cast(UploadedFiles, request.app.state.uploaded_files)  # set by `build_app`
    return ImportService(database_sessions(request), uploads)


Imports = Annotated[ImportService, Depends(import_service)]


def _import_out(view: ImportView) -> ImportOut:
    record = view.record
    return ImportOut(
        id=record.id,
        document_id=record.document_id,
        state=record.state.value,
        original_format=record.original_format,
        page_count=record.page_count,
        archived_pages=view.archived_pages,
        error_code=record.error_code,
        conversion_engine=record.conversion_engine,
        rendition_file_id=record.rendition_file_id,
        unsourced_accepted=record.unsourced_accepted,
        created_at=record.created_at,
    )


@router.post(
    "/imports",
    status_code=202,
    response_model=ImportOut,
    summary="Importer un fichier : nouveau document ou ajout à un document (P4)",
    description="Droit `document.import`, `Idempotency-Key` acceptée. Exactement un de `document` "
    "(nouveau document d'origine `import`) ou `document_id` (ajout à la fin d'un document non "
    "scellé, R13). Le fichier doit être un original d'import téléversé par l'appelant. La "
    "conversion est asynchrone : relire `GET /imports/{id}` (en-tête `Location`) jusqu'à "
    "`awaiting_review` ou `failed`. `404` (document), `409 DOCUMENT_SEALED`, "
    "`409 IMPORT_IN_PROGRESS`, `422 FILE_NOT_CLEAN`, `422 VALIDATION_ERROR` (`file_id` : "
    "`UNKNOWN_FILE`).",
)
async def create_import(
    body: ImportCreateIn, request: Request, policy: Policy, service: Imports, key: AcceptedKey
) -> JSONResponse:
    def render(done: ImportView) -> StoredResponse:
        location = str(request.app.url_path_for("read_import", import_id=str(done.record.id)))
        return idempotency.render(202, _import_out(done), {"Location": location})

    respond = IdempotentResponse(key, render)
    done = await service.create(
        policy,
        file_id=body.file_id,
        new_document=(
            None
            if body.document is None
            else NewDocument(body.document.title, body.document.description)
        ),
        document_id=body.document_id,
        on_commit=respond,
    )
    return respond.response(done)


@router.get(
    "/imports/{import_id}",
    response_model=ImportOut,
    summary="État d'un import",
    description="Visible de son créateur et des archivistes ; `404` sinon (INV-5). "
    "`archived_pages` / `page_count` donnent l'avancement de l'acceptation.",
)
async def read_import(import_id: UUID, policy: Policy, service: Imports) -> ImportOut:
    return _import_out(await service.read(policy, import_id))


def _page_out(page: ImportPageView) -> ImportPageOut:
    return ImportPageOut(
        index=page.index,
        title=page.title,
        title_is_default=page.title_is_default,
        date_start=page.date_start,
        date_end=page.date_end,
        date_precision=page.date_precision,
        sensitivity=page.sensitivity,
        author_id=page.author_id,
        reviewed=page.reviewed,
        rendition_file_id=page.rendition_file_id,
        preview_file_id=page.preview_file_id,
        created_page_id=page.created_page_id,
        etag=page.etag,
    )


@router.get(
    "/imports/{import_id}/pages",
    response_model=ImportPagesOut,
    summary="Aperçus page par page d'un import (miniature, représentation, métadonnées DOM-10)",
    description="Même visibilité que `GET /imports/{id}`. Liste vide tant que la conversion n'est "
    "pas finie. Titre par défaut « {titre du document} — page {n} » (`title_is_default`), "
    "« non datée », auteur du document. Les fichiers se demandent un à un par "
    "`GET /imports/{id}/files/{file_id}/download-url`.",
)
async def read_import_pages(
    import_id: UUID, request: Request, policy: Policy, service: Imports
) -> ImportPagesOut:
    locale = i18n.negotiate_locale(request.headers.get("accept-language"))
    found = await service.pages(policy, import_id, locale=locale)
    return ImportPagesOut(items=[_page_out(page) for page in found])


@router.get(
    "/imports/{import_id}/files/{file_id}/download-url",
    response_model=ImportFileLinkOut,
    summary="Lien signé de 60 s vers une miniature ou une représentation d'un import",
    description="Même visibilité que l'import ; `404` pour un fichier qui n'est pas l'un de ses "
    "fichiers convertis.",
)
async def import_file_url(
    import_id: UUID, file_id: UUID, request: Request, policy: Policy, service: Imports
) -> ImportFileLinkOut:
    link = await service.download_link(
        policy, import_id, file_id, file_downloads(request.app.state)
    )
    return ImportFileLinkOut(
        url=str(request.app.url_path_for("read_file", token=link.token)),
        expires_at=link.expires_at,
    )


# --- Review of an import (E7.3b, API-10) --------------------------------------------------

IfMatch = Annotated[str | None, Header(alias="If-Match")]


@router.patch(
    "/imports/{import_id}/pages/{index}",
    response_model=ImportPageOut,
    summary="Modifier les métadonnées d'une page pendant la revue (If-Match obligatoire)",
    description="Réservé au créateur de l'import, tant qu'il est `awaiting_review` "
    "(`409 IMPORT_NOT_REVIEWABLE`). Champs envoyés seulement : `title` (`null` : titre par "
    "défaut), `date` (`null` : non datée), `sensitivity` (`sacred` refusé, `422` code "
    "`SACRED_NOT_ALLOWED`, INV-12). Toute modification remet la page à « non vérifiée » "
    "(H-39). `ETag` : celui de la liste des pages ; `428` sans `If-Match`, "
    "`412 VERSION_CONFLICT` si la page a changé ; `403` pour un archiviste (lecture seule), "
    "`404` pour tout autre membre.",
)
async def update_import_page(
    import_id: UUID,
    index: int,
    body: ImportPagePatch,
    request: Request,
    response: Response,
    policy: Policy,
    service: Imports,
    if_match: IfMatch = None,
) -> ImportPageOut:
    changes = body.model_dump(exclude_unset=True)
    if "date" in changes:
        sent = body.date
        changes["date"] = None if sent is None else PageDate(sent.start, sent.end, sent.precision)
    locale = i18n.negotiate_locale(request.headers.get("accept-language"))
    page = await service.update_page(
        policy, import_id, index, if_match=if_match, changes=changes, locale=locale
    )
    response.headers["ETag"] = page.etag
    return _page_out(page)


@router.post(
    "/imports/{import_id}/pages/{index}:review",
    response_model=ImportPageOut,
    summary="Marquer une page de l'import comme vérifiée",
    description="Réservé au créateur, tant que l'import est `awaiting_review`. Rejouée, sans "
    "effet.",
)
async def review_import_page(
    import_id: UUID,
    index: int,
    request: Request,
    response: Response,
    policy: Policy,
    service: Imports,
) -> ImportPageOut:
    locale = i18n.negotiate_locale(request.headers.get("accept-language"))
    page = await service.review_page(policy, import_id, index, locale=locale)
    response.headers["ETag"] = page.etag
    return _page_out(page)


@router.post(
    "/imports/{import_id}/reject",
    response_model=ImportOut,
    summary="Abandonner un import en revue",
    description="Réservé au créateur ; `Idempotency-Key` acceptée. `awaiting_review → rejected` : "
    "aucune page n'est créée, le document reste en construction et peut recevoir un autre import "
    "(R13). L'original est purgé de `working` après 30 jours. `409 IMPORT_NOT_REVIEWABLE` sinon.",
)
async def reject_import(
    import_id: UUID, policy: Policy, service: Imports, key: AcceptedKey
) -> JSONResponse:
    def render(done: ImportView) -> StoredResponse:
        return idempotency.render(200, _import_out(done), {})

    respond = IdempotentResponse(key, render)
    done = await service.reject(policy, import_id, on_commit=respond)
    return respond.response(done)


@router.post(
    "/imports/{import_id}/accept",
    status_code=202,
    response_model=ImportAcceptedOut,
    summary="Accepter un import : archiver ses pages dans l'ordre (R12)",
    description="Réservé au créateur ; `Idempotency-Key` obligatoire. `awaiting_review → "
    "accepting` : chaque page est ensuite créée puis archivée, dans l'ordre et dans sa propre "
    "transaction, par un traitement asynchrone (API-15) ; relire `GET /imports/{id}` "
    "(`archived_pages` / `page_count`) jusqu'à `accepted` ou `failed` (`error_code`). "
    "`unsourced_accepted` vaut pour toutes les pages. `409 IMPORT_NOT_REVIEWABLE`, "
    "`422 IMPORT_PAGES_NOT_REVIEWED` (`pages`), `422 CONSENT_REQUIRED` (`pages`).",
)
async def accept_import(
    import_id: UUID,
    body: ImportAcceptIn,
    request: Request,
    policy: Policy,
    service: Imports,
    key: RequiredKey,
) -> JSONResponse:
    def render(done: ImportView) -> StoredResponse:
        location = str(request.app.url_path_for("read_import", import_id=str(done.record.id)))
        out = ImportAcceptedOut(
            id=done.record.id,
            state=done.record.state.value,
            pages_to_archive=done.record.page_count or 0,
        )
        return idempotency.render(202, out, {"Location": location})

    respond = IdempotentResponse(key, render)
    done = await service.accept(
        policy, import_id, unsourced_accepted=body.unsourced_accepted, on_commit=respond
    )
    return respond.response(done)


# --- Seal a document (E8.1, P6) -------------------------------------------------------------


def document_seal_service(request: Request) -> DocumentSealService:
    return DocumentSealService(database_sessions(request))


@router.post(
    "/documents/{document_id}/seal",
    response_model=DocumentSealOut,
    summary="Sceller un document (P6)",
    description="Droit `document.seal` (l'auteur ; l'administrateur d'un fonds institutionnel), "
    "`Idempotency-Key` obligatoire. `confirmation` = « SCELLER » suivi du slug. **Plus aucune "
    "page, erratum compris, ne pourra être ajoutée** (INV-10, DOM-09). `422 "
    "SEAL_CONFIRMATION_INVALID`, `409 IMPORT_IN_PROGRESS`, `409 DRAFT_PAGES_REMAIN` "
    "(`draft_page_ids`), `409 NO_ARCHIVED_PAGE`, `409 DOCUMENT_SEALED`.",
)
async def seal_document(
    document_id: UUID,
    body: DocumentSealIn,
    policy: Policy,
    service: Annotated[DocumentSealService, Depends(document_seal_service)],
    key: RequiredKey,
) -> JSONResponse:
    def render(done: SealedDocument) -> StoredResponse:
        out = DocumentSealOut(
            id=done.document_id,
            state="sealed",
            sealed_at=done.sealed_at,
            sealed_by=SealedByOut(id=done.sealed_by_id, display_name=done.sealed_by_name),
            page_count=done.page_count,
        )
        return idempotency.render(200, out, {})

    respond = IdempotentResponse(key, render)
    done = await service.seal(
        policy, document_id, confirmation=body.confirmation, on_commit=respond
    )
    return respond.response(done)
