"""Endpoints of `documents` (API_SPECIFICATION.md §8.3, §8.4). No rule and no rights check here
(CLAUDE.md §7.2): the services decide with `AccessPolicy`."""

from __future__ import annotations

from datetime import date
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import i18n, idempotency
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.pagination import CursorCodec, clamp_limit, cursor_codec
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.domain.blocks import NewBlock
from kimoko.modules.documents.domain.pages import PageDate
from kimoko.modules.documents.presentation import citation_out, seal_out
from kimoko.modules.documents.repositories.documents import DocumentRecord, DocumentRef
from kimoko.modules.documents.repositories.pages import PageRecord
from kimoko.modules.documents.schemas import (
    BlockFileOut,
    BlockIn,
    BlockOrderIn,
    BlockOrderOut,
    BlockOut,
    BlockPatch,
    ConsentSummaryOut,
    CorrectedPageOut,
    DocumentDetailOut,
    DocumentIn,
    DocumentOut,
    DocumentPageOut,
    DocumentPatch,
    DocumentRefOut,
    DownloadUrlOut,
    DraftOrderIn,
    DraftOrderOut,
    ErratumIn,
    ErratumRefOut,
    PageCountsOut,
    PageDateModel,
    PageDetailOut,
    PageIn,
    PageListOut,
    PageOut,
    PagePatch,
    PageWithdrawalNoticeOut,
    TrustOut,
)
from kimoko.modules.documents.services.blocks import BlockService, BlockView, WrittenBlock
from kimoko.modules.documents.services.common import (
    PageSeals,
    PageWithdrawal,
    PageWithdrawals,
    UploadedFiles,
)
from kimoko.modules.documents.services.consents import ConsentView
from kimoko.modules.documents.services.documents import (
    SORTS,
    DocumentDetail,
    DocumentService,
    DocumentView,
)
from kimoko.modules.documents.services.pages import PageService, PageView
from kimoko.modules.documents.services.timeline import TimelineService
from kimoko.modules.documents.sources_router import linked_out
from kimoko.modules.identity.api import access_policy, database_sessions, idempotency_key
from kimoko.modules.storage.api import FileDownloads, file_downloads

router = APIRouter(tags=["documents"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
Policy = Annotated[AccessPolicy, Depends(access_policy)]
Cursors = Annotated[CursorCodec, Depends(cursor_codec)]
OptionalKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]
IfMatch = Annotated[str | None, Header(alias="If-Match")]


def uploaded_files(request: Request) -> UploadedFiles:
    return cast(UploadedFiles, request.app.state.uploaded_files)  # set by `build_app`


def downloads(request: Request) -> FileDownloads:
    return file_downloads(request.app.state)


Uploads = Annotated[UploadedFiles, Depends(uploaded_files)]


def page_seals(request: Request) -> PageSeals:
    return cast(PageSeals, request.app.state.page_seals)  # set by `build_app`


def page_withdrawals(request: Request) -> PageWithdrawals:
    return cast(PageWithdrawals, request.app.state.page_withdrawals)  # set by `build_app`


Seals = Annotated[PageSeals, Depends(page_seals)]
Withdrawals = Annotated[PageWithdrawals, Depends(page_withdrawals)]
Downloads = Annotated[FileDownloads, Depends(downloads)]


@router.get(
    "/documents",
    response_model=DocumentPageOut,
    summary="Mes documents et documents lisibles de l'organisation",
    description="Les droits sont appliqués dans la requête (INV-4) : un document en construction "
    "n'est listé que pour son auteur et ses invités (R1, DOM-12). `mine=true` : les miens.",
)
async def list_documents(
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    mine: Annotated[bool, Query()] = False,
    state: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    sort: Annotated[str, Query(description=f"Parmi {', '.join(SORTS)}.")] = "updated",
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> DocumentPageOut:
    page = await DocumentService(sessions, cursors).list(
        policy, mine=mine, state=state, q=q, sort=sort, limit=clamp_limit(limit), cursor=cursor
    )
    return DocumentPageOut(items=[_out(r) for r in page.items], next_cursor=page.next_cursor)


@router.post(
    "/documents",
    status_code=201,
    response_model=DocumentOut,
    summary="Créer un document en construction (P1)",
    description="`Idempotency-Key` acceptée. `SLUG_TAKEN` si le slug demandé existe déjà.",
)
async def create_document(
    body: DocumentIn, policy: Policy, sessions: Sessions, cursors: Cursors, key: OptionalKey
) -> JSONResponse:
    def render(view: DocumentView) -> StoredResponse:
        return idempotency.render(201, _out(view.record), {"ETag": view.etag})

    respond = IdempotentResponse(key, render)
    view = await DocumentService(sessions, cursors).create(
        policy, **body.model_dump(), on_commit=respond
    )
    return respond.response(view)


@router.get(
    "/documents/{document_id}",
    response_model=DocumentDetailOut,
    summary="Détail d'un document, compteurs de pages et actions permises",
)
async def get_document(
    document_id: UUID, response: Response, policy: Policy, sessions: Sessions, cursors: Cursors
) -> DocumentDetailOut:
    detail = await DocumentService(sessions, cursors).get(policy, document_id)
    response.headers["ETag"] = detail.etag
    return _detail(detail)


@router.patch(
    "/documents/{document_id}",
    response_model=DocumentDetailOut,
    summary="Modifier un document (If-Match obligatoire)",
    description="Champs envoyés seulement. `428` sans `If-Match`, `412 VERSION_CONFLICT` si la "
    "version a changé, `409 SLUG_FROZEN` après la 1re page archivée, `DOCUMENT_SEALED` si scellé "
    "(seule la visibilité interne change alors).",
)
async def update_document(
    document_id: UUID,
    body: DocumentPatch,
    response: Response,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    if_match: IfMatch = None,
) -> DocumentDetailOut:
    detail = await DocumentService(sessions, cursors).update(
        policy,
        document_id,
        if_match=if_match,
        changes=body.model_dump(exclude_unset=True),
    )
    response.headers["ETag"] = detail.etag
    return _detail(detail)


@router.get(
    "/documents/{document_id}/pages",
    response_model=PageListOut,
    summary="Pages d'un document : archivées par numéro, puis brouillons visibles",
    description="Un brouillon n'est visible que de l'auteur et des invités (R1) ; sur un fonds "
    "institutionnel, aussi de l'archiviste ou de l'administrateur qui l'a créé (ADR 0023).",
)
async def list_pages(
    document_id: UUID,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    state: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> PageListOut:
    listing = await PageService(sessions, cursors).list(
        policy, document_id, state=state, limit=clamp_limit(limit), cursor=cursor
    )
    return PageListOut(items=[_page_out(r) for r in listing.items], next_cursor=listing.next_cursor)


@router.get(
    "/documents/{document_id}/timeline",
    response_model=PageListOut,
    summary="Vue chronologique : pages archivées datées, puis non datées",
    description="Pages archivées seulement, jamais un brouillon (les pages retirées viendront avec "
    "E12). Les pages datées par date de début puis numéro, ensuite les non datées par numéro, dans "
    "le même flux paginé. `from` et `to` (AAAA-MM-JJ) gardent les pages datées dont la période "
    "chevauche l'intervalle et écartent les non datées ; `from` postérieur à `to` : 422.",
)
async def document_timeline(
    document_id: UUID,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> PageListOut:
    listing = await TimelineService(sessions, cursors).list(
        policy, document_id, start=start, end=end, limit=clamp_limit(limit), cursor=cursor
    )
    return PageListOut(items=[_page_out(r) for r in listing.items], next_cursor=listing.next_cursor)


@router.post(
    "/documents/{document_id}/pages",
    status_code=201,
    response_model=PageDetailOut,
    summary="Ajouter une page en construction à la fin (P2)",
    description="`Idempotency-Key` acceptée. Blocs facultatifs. `DOCUMENT_SEALED` sur un document "
    "scellé, `FILE_NOT_CLEAN` pour un fichier non sain.",
)
async def create_page(
    document_id: UUID,
    body: PageIn,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    uploads: Uploads,
    key: OptionalKey,
) -> JSONResponse:
    def render(view: PageView) -> StoredResponse:
        return idempotency.render(201, _page_detail(view), {"ETag": view.etag})

    respond = IdempotentResponse(key, render)
    view = await PageService(sessions, cursors, uploads).create(
        policy,
        document_id,
        title=body.title,
        section_label=body.section_label,
        page_date=_page_date(body.date),
        author_label=body.author_label,
        unsourced_accepted=body.unsourced_accepted,
        blocks=[_new_block(b) for b in body.blocks],
        on_commit=respond,
    )
    return respond.response(view)


@router.post(
    "/documents/{document_id}/pages:reorder",
    response_model=DraftOrderOut,
    summary="Réordonner les brouillons (H-07)",
    description="Tous les brouillons visibles, dans le nouvel ordre, sinon `REORDER_SET_MISMATCH`.",
)
async def reorder_pages(
    document_id: UUID,
    body: DraftOrderIn,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    key: OptionalKey,
) -> JSONResponse:
    def render(drafts: list[PageRecord]) -> StoredResponse:
        return idempotency.render(200, DraftOrderOut(items=[_page_out(r) for r in drafts]))

    respond = IdempotentResponse(key, render)
    drafts = await PageService(sessions, cursors).reorder(
        policy, document_id, body.draft_page_ids, on_commit=respond
    )
    return respond.response(drafts)


@router.get("/pages/{page_id}", response_model=PageDetailOut, summary="Une page et son ETag")
async def get_page(
    page_id: UUID,
    request: Request,
    response: Response,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    seals: Seals,
    withdrawals: Withdrawals,
) -> PageDetailOut:
    view = await PageService(sessions, cursors, seals=seals, withdrawals=withdrawals).get(
        policy, page_id
    )
    response.headers["ETag"] = view.etag
    return _page_detail(view, i18n.negotiate_locale(request.headers.get("accept-language")))


@router.post(
    "/pages/{page_id}/errata",
    status_code=201,
    response_model=PageDetailOut,
    summary="Préparer un erratum d'une page archivée (P7)",
    description="`Idempotency-Key` acceptée. Crée une page en construction à la fin du document, "
    "liée à la page corrigée (`corrects_page`). `422 ERRATUM_TARGET_INVALID` si la page n'est "
    "pas archivée, `409 DOCUMENT_SEALED` sur un document scellé (DOM-09). Le renvoi n'apparaît "
    "sur la page corrigée (`errata`) qu'une fois l'erratum archivé.",
)
async def create_erratum(
    page_id: UUID,
    body: ErratumIn,
    request: Request,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    key: OptionalKey,
) -> JSONResponse:
    locale = i18n.negotiate_locale(request.headers.get("accept-language"))

    def render(view: PageView) -> StoredResponse:
        return idempotency.render(201, _page_detail(view, locale), {"ETag": view.etag})

    respond = IdempotentResponse(key, render)
    view = await PageService(sessions, cursors).create_erratum(
        policy, page_id, title=body.title, locale=locale, on_commit=respond
    )
    return respond.response(view)


@router.patch(
    "/pages/{page_id}",
    response_model=PageDetailOut,
    summary="Modifier une page en construction (If-Match obligatoire)",
    description="`428` sans `If-Match`, `412 VERSION_CONFLICT` si la version a changé, "
    "`409 PAGE_SEALED` sur une page qui n'est plus en construction.",
)
async def update_page(
    page_id: UUID,
    body: PagePatch,
    response: Response,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    if_match: IfMatch = None,
) -> PageDetailOut:
    changes = body.model_dump(exclude_unset=True)
    if "date" in changes:
        changes["date"] = _page_date(body.date)
    view = await PageService(sessions, cursors).update(
        policy, page_id, if_match=if_match, changes=changes
    )
    response.headers["ETag"] = view.etag
    return _page_detail(view)


@router.delete(
    "/pages/{page_id}",
    status_code=204,
    summary="Supprimer une page en construction (If-Match obligatoire)",
)
async def delete_page(
    page_id: UUID,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    if_match: IfMatch = None,
) -> Response:
    await PageService(sessions, cursors).delete(policy, page_id, if_match=if_match)
    return Response(status_code=204)


@router.post(
    "/pages/{page_id}/blocks",
    status_code=201,
    response_model=BlockOut,
    summary="Ajouter un bloc à la fin d'une page en construction (If-Match de la page)",
    description="`Idempotency-Key` acceptée. L'`ETag` renvoyé est celui de la page. "
    "`409 PAGE_SEALED`, `422 FILE_NOT_CLEAN`.",
)
async def create_block(
    page_id: UUID,
    body: BlockIn,
    policy: Policy,
    sessions: Sessions,
    uploads: Uploads,
    key: OptionalKey,
    if_match: IfMatch = None,
) -> JSONResponse:
    def render(written: WrittenBlock) -> StoredResponse:
        return idempotency.render(201, _block_out(written.block), {"ETag": written.etag})

    respond = IdempotentResponse(key, render)
    written = await BlockService(sessions, uploads).add(
        policy, page_id, _new_block(body), if_match=if_match, on_commit=respond
    )
    return respond.response(written)


@router.patch(
    "/blocks/{block_id}",
    response_model=BlockOut,
    summary="Modifier un bloc d'une page en construction (If-Match de la page)",
    description="Champs envoyés seulement ; le type ne change pas. `ETag` : celui de la page.",
)
async def update_block(
    block_id: UUID,
    body: BlockPatch,
    response: Response,
    policy: Policy,
    sessions: Sessions,
    uploads: Uploads,
    if_match: IfMatch = None,
) -> BlockOut:
    written = await BlockService(sessions, uploads).update(
        policy, block_id, if_match=if_match, changes=body.model_dump(exclude_unset=True)
    )
    response.headers["ETag"] = written.etag
    return _block_out(written.block)


@router.delete(
    "/blocks/{block_id}",
    status_code=204,
    summary="Supprimer un bloc d'une page en construction (If-Match de la page)",
)
async def delete_block(
    block_id: UUID,
    policy: Policy,
    sessions: Sessions,
    uploads: Uploads,
    if_match: IfMatch = None,
) -> Response:
    etag = await BlockService(sessions, uploads).delete(policy, block_id, if_match=if_match)
    return Response(status_code=204, headers={"ETag": etag})


@router.post(
    "/pages/{page_id}/blocks:reorder",
    response_model=BlockOrderOut,
    summary="Réordonner les blocs d'une page en construction (If-Match de la page)",
    description="Tous les blocs de la page, sinon `REORDER_SET_MISMATCH`.",
)
async def reorder_blocks(
    page_id: UUID,
    body: BlockOrderIn,
    response: Response,
    policy: Policy,
    sessions: Sessions,
    uploads: Uploads,
    if_match: IfMatch = None,
) -> BlockOrderOut:
    order = await BlockService(sessions, uploads).reorder(
        policy, page_id, body.block_ids, if_match=if_match
    )
    response.headers["ETag"] = order.etag
    return BlockOrderOut(items=[_block_out(v) for v in order.items])


@router.get(
    "/pages/{page_id}/files/{file_id}:download-url",
    response_model=DownloadUrlOut,
    summary="Lien de 60 secondes vers le fichier d'un bloc",
    description="Droit de lire la page ; la lecture d'un original est journalisée "
    "(`FILE_ACCESSED`). Page retirée : ses deux approbateurs seulement, lecture journalisée "
    "(`PAGE_QUARANTINE_READ`, H-02) ; `404` pour les autres.",
)
async def block_file_url(
    page_id: UUID,
    file_id: UUID,
    request: Request,
    policy: Policy,
    sessions: Sessions,
    uploads: Uploads,
    service: Downloads,
    withdrawals: Withdrawals,
) -> DownloadUrlOut:
    link = await BlockService(sessions, uploads).download_link(
        policy, page_id, file_id, service, withdrawals=withdrawals
    )
    url = str(request.app.url_path_for("read_file", token=link.token))
    return DownloadUrlOut(url=url, expires_at=link.expires_at)


def _new_block(body: BlockIn) -> NewBlock:
    return NewBlock(**body.model_dump())


def _block_out(view: BlockView) -> BlockOut:
    record, file = view.record, view.file
    return BlockOut(
        id=record.id,
        position=record.position,
        type=record.type,
        text_content=record.text_content,
        text_plain=record.text_plain,
        file=None
        if file is None
        else BlockFileOut(
            id=file.id,
            media_type=file.media_type,
            size_bytes=file.size_bytes,
            sha256=file.sha256,
        ),
        caption=record.caption,
        language=record.language,
        trust=TrustOut.model_validate(record, from_attributes=True),
        sensitivity=record.sensitivity,
        sacred_archive_requested=record.sacred_archive_requested,
        unsourced=record.unsourced,
        sources=[linked_out(item) for item in view.sources],
        consents=[_consent_summary(c) for c in view.consents],
    )


def _consent_summary(view: ConsentView) -> ConsentSummaryOut:
    record = view.record
    return ConsentSummaryOut(
        id=record.id, consent_type=record.consent_type, scope=record.scope, valid=view.valid
    )


def _page_date(model: PageDateModel | None) -> PageDate | None:
    return None if model is None else PageDate(model.start, model.end, model.precision)


def _page_out(record: PageRecord) -> PageOut:
    return PageOut.model_validate(
        {
            "id": record.id,
            "document_id": record.document_id,
            "state": record.state,
            "number": record.number,
            "draft_position": record.draft_position,
            "title": record.title,
            "section_label": record.section_label,
            "date": {
                "start": record.page_date_start,
                "end": record.page_date_end,
                "precision": record.date_precision,
            },
            "author_label": record.author_label,
            "unsourced_accepted": record.unsourced_accepted,
            "corrects_page_id": record.corrects_page_id,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
        }
    )


def _page_detail(view: PageView, locale: str = "fr") -> PageDetailOut:
    seal, citation = view.seal, None
    if seal is not None and view.record.number is not None:
        citation = citation_out(
            seal, title=view.document_title, number=view.record.number, locale=locale
        )
    corrects = view.corrects_page
    return PageDetailOut(
        **_page_out(view.record).model_dump(),
        corrects_page=None
        if corrects is None
        else CorrectedPageOut(id=corrects.page_id, number=corrects.number),
        errata=[ErratumRefOut(page_id=e.page_id, number=e.number) for e in view.errata],
        seal=None if seal is None else seal_out(seal),
        citation=citation,
        withdrawal=None if view.withdrawal is None else _withdrawal_out(view.withdrawal),
        can=view.can,
        blocks=[_block_out(b) for b in view.blocks],
        consents=[_consent_summary(c) for c in view.consents],
    )


def _withdrawal_out(withdrawal: PageWithdrawal) -> PageWithdrawalNoticeOut:
    return PageWithdrawalNoticeOut(
        withdrawn_at=withdrawal.withdrawn_at,
        public_notice=withdrawal.public_notice,
        quarantine_read=withdrawal.quarantine_read,
        content_erased=withdrawal.content_erased,
    )


def _out(record: DocumentRecord) -> DocumentOut:
    return DocumentOut(
        id=record.id,
        slug=record.slug,
        title=record.title,
        description=record.description,
        author_id=record.author_id,
        is_institutional=record.is_institutional,
        state=record.state,
        internal_visibility=record.internal_visibility,
        language=record.language,
        category=record.category,
        doc_type=record.doc_type,
        continues_document_id=record.continues_document_id,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _detail(detail: DocumentDetail) -> DocumentDetailOut:
    return DocumentDetailOut(
        **_out(detail.record).model_dump(),
        pages=PageCountsOut(archived=detail.pages.archived, drafts=detail.pages.drafts),
        can=detail.can,
        continues=None if detail.continues is None else _ref_out(detail.continues),
        followed_by=[_ref_out(ref) for ref in detail.followed_by],
    )


def _ref_out(ref: DocumentRef) -> DocumentRefOut:
    return DocumentRefOut(id=ref.id, slug=ref.slug, title=ref.title, state=ref.state)
