"""Endpoints of the publication requests (API_SPECIFICATION.md §9.6, E10.2b). No rule and no
rights check here (CLAUDE.md §7.2): `PublicationRequestService` decides with `AccessPolicy`.
`authorize` and `recheck` come with E10.3; the withdrawal of a publication with E12.1a, its
suspension and resumption with E12.1b (`PublicationLifecycleService`); their reading with
E12.1c1 (`PublicationQueryService`), the change of their options with E12.1c2
(`PublicationOptionsService`)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import idempotency
from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.pagination import CursorCodec, clamp_limit, cursor_codec
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.identity.api import (
    access_policy,
    database_sessions,
    idempotency_key,
    platform_access_policy,
    required_idempotency_key,
)
from kimoko.modules.publication.domain.checks import CheckOutcome, Severity
from kimoko.modules.publication.domain.future_pages import FuturePageState
from kimoko.modules.publication.domain.options import RequestOptions
from kimoko.modules.publication.domain.publication_state import PublicationState
from kimoko.modules.publication.domain.reports import ReportAction, ReportState
from kimoko.modules.publication.domain.request_state import RequestState, can_transition
from kimoko.modules.publication.domain.scope import ScopeItem, ScopeItemType
from kimoko.modules.publication.repositories.checks import LastRun, ResultRecord
from kimoko.modules.publication.repositories.policies import PolicyRecord
from kimoko.modules.publication.schemas import (
    PlatformPublicationOut,
    PublicationAuthorizedOut,
    PublicationAuthorizeIn,
    PublicationCan,
    PublicationCheckOverrideIn,
    PublicationCheckOverrideOut,
    PublicationCheckResultOut,
    PublicationCheckRunOut,
    PublicationCheckTargetOut,
    PublicationFuturePageOut,
    PublicationHistoryEntryOut,
    PublicationHistoryOut,
    PublicationListOut,
    PublicationOut,
    PublicationPageOut,
    PublicationPageRecheckOut,
    PublicationPolicyIn,
    PublicationPolicyListOut,
    PublicationPolicyOut,
    PublicationReportListOut,
    PublicationReportOut,
    PublicationReportResolvedOut,
    PublicationReportResolveIn,
    PublicationRequestCan,
    PublicationRequestIn,
    PublicationRequestListOut,
    PublicationRequestOut,
    PublicationRequestPatch,
    PublicationRequestSummaryOut,
    PublicationResolvedPageOut,
    PublicationResolvedScopeOut,
    PublicationScopeErrorOut,
    PublicationScopeItemModel,
    PublicationStateOut,
    PublicationSummaryOut,
    PublicationSuspendIn,
    PublicationUpdateIn,
    PublicationWarningOut,
    PublicationWithdrawIn,
)
from kimoko.modules.publication.services.future_page_decisions import PageRecheckStarted
from kimoko.modules.publication.services.lifecycle import (
    PublicationLifecycleService,
    PublicationMove,
)
from kimoko.modules.publication.services.options import OPTION_FIELDS, PublicationOptionsService
from kimoko.modules.publication.services.policies import PolicyService
from kimoko.modules.publication.services.publications import (
    PublicationDetail,
    PublicationQueryService,
    PublicationSummary,
)
from kimoko.modules.publication.services.reports import (
    PublicationReportService,
    ReportResolved,
)
from kimoko.modules.publication.services.requests import (
    AuthorizationStarted,
    OverrideDone,
    PublicationRequestService,
    RequestView,
)

router = APIRouter(tags=["publication"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
Policy = Annotated[AccessPolicy, Depends(access_policy)]
PlatformPolicy = Annotated[AccessPolicy, Depends(platform_access_policy)]
Cursors = Annotated[CursorCodec, Depends(cursor_codec)]
OptionalKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]
IfMatch = Annotated[str | None, Header(alias="If-Match")]


def portal_url(request: Request) -> str | None:
    """The portal address (`app.state.portal_url`, `KIMOKO_PUBLIC_URL`), for the public link;
    None when the application was built without it (the link is then left out)."""
    value = getattr(request.app.state, "portal_url", None)
    return value if isinstance(value, str) else None


PortalUrl = Annotated[str | None, Depends(portal_url)]

_OPTION_FIELDS = (
    "public_title",
    "public_description",
    "license",
    "download_terms",
    "expires_at",
    "include_future_pages",
)


def _items(models: list[PublicationScopeItemModel]) -> list[ScopeItem]:
    return [
        ScopeItem(
            ScopeItemType(m.type), page_id=m.page_id, block_id=m.block_id, excluded=m.excluded
        )
        for m in models
    ]


def _item_out(item: ScopeItem) -> PublicationScopeItemModel:
    return PublicationScopeItemModel(
        type=item.item_type.value,
        page_id=item.page_id,
        block_id=item.block_id,
        excluded=item.excluded,
    )


def _resolved(view: RequestView) -> PublicationResolvedScopeOut | None:
    """§9.6 `resolved_scope`: the archived pages covered, with their number and their blocks
    (`"all"` when every block of the page is kept), and the numbers of the archived pages left
    out."""
    resolution, catalog = view.resolution, view.catalog
    if resolution is None or catalog is None:
        return None
    covered = set(resolution.page_ids)
    kept = set(resolution.block_ids)
    pages: list[PublicationResolvedPageOut] = []
    for page in catalog.pages:
        if page.id not in covered or page.number is None:
            continue
        own = [block.id for block in catalog.blocks if block.page_id == page.id]
        chosen = [block_id for block_id in own if block_id in kept]
        pages.append(
            PublicationResolvedPageOut(
                page_id=page.id,
                number=page.number,
                blocks="all" if len(chosen) == len(own) else chosen,
            )
        )
    excluded = [
        page.number
        for page in catalog.pages
        if page.state == "archived" and page.number is not None and page.id not in covered
    ]
    return PublicationResolvedScopeOut(
        pages=pages,
        excluded_pages=excluded,
        future_pages_included=view.request.options.include_future_pages,
    )


def _check_run(view: RequestView) -> PublicationCheckRunOut | None:
    """The latest campaign of the request with its results."""
    if view.last_run is None:
        return None
    return _run_out(view, view.last_run, view.ready)


def _future_pages(view: RequestView) -> list[PublicationFuturePageOut]:
    """The latest campaign of each future page (E11.7c, ADR 0081)."""
    return [
        PublicationFuturePageOut(
            page_id=page.page_id,
            number=page.number,
            state=page.state.value,
            last_check_run=_run_out(view, page.last_run, page.ready),
            can_recheck=view.can_authorize
            and view.request.state is RequestState.PUBLISHED
            and page.state is FuturePageState.BLOCKED,
        )
        for page in view.future_pages
    ]


def _run_out(view: RequestView, run: LastRun, ready: bool) -> PublicationCheckRunOut:
    """A campaign with its results. A target is named by what the author sees (the number of a
    page, the position of a block), never by content (DB-17)."""
    catalog = view.catalog
    numbers = {p.id: p.number for p in catalog.pages} if catalog else {}
    blocks = {b.id: b for b in catalog.blocks} if catalog else {}

    def target(result: ResultRecord) -> PublicationCheckTargetOut:
        if result.target_type == "page" and result.target_id is not None:
            return PublicationCheckTargetOut(type="page", number=numbers.get(result.target_id))
        if result.target_type == "block" and result.target_id in blocks:
            block = blocks[result.target_id]
            return PublicationCheckTargetOut(
                type="block", page_number=numbers.get(block.page_id), block_position=block.position
            )
        return PublicationCheckTargetOut(type=result.target_type)

    return PublicationCheckRunOut(
        id=run.id,
        started_at=run.started_at,
        finished_at=run.finished_at,
        engine_version=run.engine_version,
        ready=ready,
        results=[
            PublicationCheckResultOut(
                id=r.id,
                policy_code=r.policy_code,
                policy_version=r.policy_version,
                severity=r.severity.value,
                target=target(r),
                outcome=r.outcome.value,
                details=r.details,
                overridable=r.outcome is CheckOutcome.UNCERTAIN
                and r.severity is Severity.BLOCKING
                and not r.lifted,
                overridden=r.lifted,
            )
            for r in run.results
        ],
    )


def _out(view: RequestView) -> PublicationRequestOut:
    record = view.request
    options = record.options
    warnings = (
        []
        if view.resolution is None
        else [
            PublicationWarningOut(code=w.value, count=n)
            for w, n in view.resolution.warnings.items()
        ]
    )
    return PublicationRequestOut(
        id=record.id,
        document_id=record.document_id,
        state=record.state.value,
        requested_at=record.requested_at,
        updated_at=record.updated_at,
        public_title=options.public_title,
        public_description=options.public_description,
        license=options.license,
        download_terms=options.download_terms,
        expires_at=options.expires_at,
        include_future_pages=options.include_future_pages,
        scope=[_item_out(item) for item in view.scope],
        resolved_scope=_resolved(view),
        scope_error=None
        if view.scope_error is None
        else PublicationScopeErrorOut(code=view.scope_error.value),
        warnings=warnings,
        last_check_run=_check_run(view),
        future_pages=_future_pages(view),
        can=PublicationRequestCan(
            update=record.state is RequestState.DRAFT,
            submit=can_transition(record.state, RequestState.AWAITING_AUTHORIZATION),
            cancel=can_transition(record.state, RequestState.CANCELLED),
            authorize=view.can_authorize and record.state is RequestState.AWAITING_AUTHORIZATION,
            recheck=view.can_authorize and record.state is RequestState.NEEDS_CORRECTION,
        ),
    )


def _service(
    sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec
) -> PublicationRequestService:
    return PublicationRequestService(sessions, cursors)


@router.post(
    "/publication-requests",
    status_code=201,
    response_model=PublicationRequestOut,
    summary="Créer une demande de publication en brouillon (P5)",
    description="`Idempotency-Key` acceptée. Le périmètre est résolu aussitôt : `422 "
    "SCOPE_NOT_ARCHIVED` (page ou bloc non archivé), `422 SACRED_NOT_PUBLISHABLE` (bloc `sacred` "
    "ou `restricted` demandé), `422 VALIDATION_ERROR` (champ `scope`). Seul l'auteur du document "
    "demande ; sinon `404`. Les `warnings` n'empêchent rien.",
)
async def create_request(
    body: PublicationRequestIn,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    key: OptionalKey,
) -> JSONResponse:
    def render(view: RequestView) -> StoredResponse:
        return idempotency.render(201, _out(view), {"ETag": view.etag})

    respond = IdempotentResponse(key, render)
    view = await _service(sessions, cursors).create(
        policy,
        body.document_id,
        scope=_items(body.scope),
        options=RequestOptions(
            public_title=body.public_title,
            public_description=body.public_description,
            license=body.license,
            download_terms=body.download_terms,
            expires_at=body.expires_at,
            include_future_pages=body.include_future_pages,
        ),
        on_commit=respond,
    )
    return respond.response(view)


@router.get(
    "/publication-requests",
    response_model=PublicationRequestListOut,
    summary="Mes demandes de publication",
    description="Les demandes sur les documents dont l'appelant est l'auteur, les plus récentes "
    "d'abord. Un document qui n'est pas le sien donne une liste vide.",
)
async def list_requests(
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    document_id: Annotated[UUID | None, Query()] = None,
    state: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> PublicationRequestListOut:
    try:
        wanted = None if state is None else RequestState(state)
    except ValueError:
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("state", "INVALID", "invalid")]
        ) from None
    page = await _service(sessions, cursors).list(
        policy, document_id=document_id, state=wanted, limit=clamp_limit(limit), cursor=cursor
    )
    return PublicationRequestListOut(
        items=[
            PublicationRequestSummaryOut(
                id=r.id,
                document_id=r.document_id,
                state=r.state.value,
                requested_at=r.requested_at,
                updated_at=r.updated_at,
                public_title=r.options.public_title,
            )
            for r in page.items
        ],
        next_cursor=page.next_cursor,
    )


@router.get(
    "/publication-requests/{request_id}",
    response_model=PublicationRequestOut,
    summary="Détail d'une demande, périmètre résolu et avertissements",
    description="Le périmètre est recalculé à chaque lecture. Si une page a été retirée depuis, la "
    "réponse reste `200` avec `resolved_scope: null` et `scope_error` : l'auteur peut encore la "
    "lire, la corriger ou l'annuler. La dernière campagne de contrôles viendra avec E10.3.",
)
async def get_request(
    request_id: UUID, response: Response, policy: Policy, sessions: Sessions, cursors: Cursors
) -> PublicationRequestOut:
    view = await _service(sessions, cursors).get(policy, request_id)
    response.headers["ETag"] = view.etag
    return _out(view)


@router.patch(
    "/publication-requests/{request_id}",
    response_model=PublicationRequestOut,
    summary="Modifier le périmètre et les options (brouillon, If-Match obligatoire)",
    description="Champs envoyés seulement ; `scope` remplace tout le périmètre ; `null` efface "
    "`public_description`, `license` et `expires_at`. `428` sans `If-Match`, `412 "
    "VERSION_CONFLICT`, `409 PUBLICATION_INVALID_TRANSITION` hors `draft`.",
)
async def update_request(
    request_id: UUID,
    body: PublicationRequestPatch,
    response: Response,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    if_match: IfMatch = None,
) -> PublicationRequestOut:
    sent = body.model_dump(exclude_unset=True)
    view = await _service(sessions, cursors).update(
        policy,
        request_id,
        if_match=if_match if if_match is not None else "",
        scope=_items(body.scope) if body.scope is not None else None,
        changes={name: sent[name] for name in _OPTION_FIELDS if name in sent},
    )
    response.headers["ETag"] = view.etag
    return _out(view)


@router.post(
    "/publication-requests/{request_id}/submit",
    response_model=PublicationRequestOut,
    summary="Soumettre la demande à l'autorisation (draft → awaiting_authorization)",
    description="`Idempotency-Key` acceptée. Le périmètre est résolu de nouveau : `422 "
    "SCOPE_NOT_ARCHIVED` si une page a été retirée, `422 VALIDATION_ERROR` (`EMPTY`) s'il ne "
    "couvre aucune page, `409 PUBLICATION_INVALID_TRANSITION` hors `draft`.",
)
async def submit_request(
    request_id: UUID, policy: Policy, sessions: Sessions, cursors: Cursors, key: OptionalKey
) -> JSONResponse:
    def render(view: RequestView) -> StoredResponse:
        return idempotency.render(200, _out(view), {"ETag": view.etag})

    respond = IdempotentResponse(key, render)
    view = await _service(sessions, cursors).submit(policy, request_id, on_commit=respond)
    return respond.response(view)


@router.post(
    "/publication-requests/{request_id}/cancel",
    response_model=PublicationRequestOut,
    summary="Annuler la demande (draft, awaiting_authorization ou needs_correction)",
    description="`Idempotency-Key` acceptée. `409 PUBLICATION_INVALID_TRANSITION` sinon.",
)
async def cancel_request(
    request_id: UUID, policy: Policy, sessions: Sessions, cursors: Cursors, key: OptionalKey
) -> JSONResponse:
    def render(view: RequestView) -> StoredResponse:
        return idempotency.render(200, _out(view), {"ETag": view.etag})

    respond = IdempotentResponse(key, render)
    view = await _service(sessions, cursors).cancel(policy, request_id, on_commit=respond)
    return respond.response(view)


RequiredKey = Annotated[IdempotentRequest, Depends(required_idempotency_key)]


def _started(started: AuthorizationStarted) -> StoredResponse:
    request_id = started.request.id
    return idempotency.render(
        202,
        PublicationAuthorizedOut(
            id=request_id, state=started.request.state.value, check_run_id=started.run_id
        ),
        {"Location": f"/api/v1/publication-requests/{request_id}"},
    )


@router.post(
    "/publication-requests/{request_id}/authorize",
    status_code=202,
    response_model=PublicationAuthorizedOut,
    summary="Autoriser la publication et lancer les contrôles (§9.7)",
    description="`Idempotency-Key` obligatoire (`428`). Réservé à l'auteur du document, à "
    "l'archiviste d'un fonds institutionnel et à l'administrateur (second facteur selon le rôle) ; "
    "tout autre appelant : `404`. `422 DECLARATION_REQUIRED` (déclaration refusée ou version "
    "périmée), `422 RIGHTS_REQUIRED` (licence absente), `409 PUBLICATION_INVALID_TRANSITION` hors "
    "`awaiting_authorization`. La demande passe à `checking` ; les résultats se lisent sur "
    "`GET /publication-requests/{id}` (`last_check_run`).",
)
async def authorize_request(
    request_id: UUID,
    body: PublicationAuthorizeIn,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    key: RequiredKey,
) -> JSONResponse:
    respond = IdempotentResponse(key, _started)
    started = await _service(sessions, cursors).authorize(
        policy,
        request_id,
        declaration_version=body.declaration_version,
        accepted=body.declaration_accepted,
        on_commit=respond,
    )
    return respond.response(started)


@router.post(
    "/publication-requests/{request_id}/recheck",
    status_code=202,
    response_model=PublicationAuthorizedOut,
    summary="Relancer les contrôles après correction (needs_correction → checking)",
    description="`Idempotency-Key` acceptée. Mêmes droits qu'`authorize`. `409 "
    "PUBLICATION_INVALID_TRANSITION` hors `needs_correction`. Ouvre une nouvelle campagne ; les "
    "précédentes sont conservées.",
)
async def recheck_request(
    request_id: UUID, policy: Policy, sessions: Sessions, cursors: Cursors, key: OptionalKey
) -> JSONResponse:
    respond = IdempotentResponse(key, _started)
    started = await _service(sessions, cursors).recheck(policy, request_id, on_commit=respond)
    return respond.response(started)


def _page_recheck(started: PageRecheckStarted) -> StoredResponse:
    request_id = started.request_id
    return idempotency.render(
        202,
        PublicationPageRecheckOut(
            request_id=request_id,
            page_id=started.page_id,
            check_run_id=started.run_id,
            state=started.state.value,
        ),
        {"Location": f"/api/v1/publication-requests/{request_id}"},
    )


@router.post(
    "/publication-requests/{request_id}/pages/{page_id}/recheck",
    status_code=202,
    response_model=PublicationPageRecheckOut,
    summary="Relancer les contrôles d'une page future bloquée (E11.7c)",
    description="`Idempotency-Key` acceptée. Mêmes droits qu'`authorize` ; tout autre appelant, ou "
    "une page hors du document : `404`. La demande reste `published`. `409 "
    "PUBLICATION_INVALID_TRANSITION` si la demande ou sa publication n'est pas `published`, ou "
    "(`extensions.reason`) si les pages futures sont coupées (`future_pages_off`), si la page est "
    "publiée (`page_published`), si sa campagne court (`run_in_progress`) ou si elle n'est pas "
    "bloquée (`page_not_blocked`). Ouvre une campagne limitée à la page ; tout `passed` : la page "
    "est ajoutée par le publisher, sinon l'auteur est notifié.",
)
async def recheck_future_page(
    request_id: UUID,
    page_id: UUID,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    key: OptionalKey,
) -> JSONResponse:
    respond = IdempotentResponse(key, _page_recheck)
    started = await _service(sessions, cursors).recheck_page(
        policy, request_id, page_id, on_commit=respond
    )
    return respond.response(started)


def _ended(ended: PublicationMove) -> StoredResponse:
    return idempotency.render(
        202,
        PublicationStateOut(
            id=ended.publication_id,
            request_id=ended.request_id,
            state=ended.state.value,
            ended_at=ended.ended_at,
        ),
    )


@router.post(
    "/publications/{publication_id}/withdraw",
    status_code=202,
    response_model=PublicationStateOut,
    summary="Retirer une publication (H-23)",
    description="`Idempotency-Key` obligatoire (`428`). Réservé à l'auteur du document, à "
    "l'archiviste et à l'administrateur ; tout autre appelant : `404`. Corps `{ reason }`, 10 à "
    "1000 caractères (`422 VALIDATION_ERROR`). `409 PUBLICATION_INVALID_TRANSITION` hors "
    "`published` et `suspended`. La publication et sa demande passent à `withdrawn` ; le "
    "publisher supprime ensuite la copie publique (portail, recherche, bucket, cache) et le "
    "moissonnage OAI-PMH signale la suppression. La page archivée n'est pas touchée.",
)
async def withdraw_publication(
    publication_id: UUID,
    body: PublicationWithdrawIn,
    policy: Policy,
    sessions: Sessions,
    key: RequiredKey,
) -> JSONResponse:
    respond = IdempotentResponse(key, _ended)
    ended = await PublicationLifecycleService(sessions).withdraw(
        policy, publication_id, body.reason, on_commit=respond
    )
    return respond.response(ended)


@router.post(
    "/publications/{publication_id}/suspend",
    status_code=202,
    response_model=PublicationStateOut,
    summary="Suspendre une publication (modération, H-12)",
    description="`Idempotency-Key` obligatoire (`428`). Réservé à l'administrateur de "
    "l'organisation ; tout autre appelant : `404`. Corps `{ reason }`, 10 à 1000 caractères "
    "(`422 VALIDATION_ERROR`). `409 PUBLICATION_INVALID_TRANSITION` hors `published`. La "
    "publication et sa demande passent à `suspended` ; le publisher supprime ensuite la copie "
    "publique (portail, recherche, bucket, cache ; OAI-PMH signale la suppression) et garde les "
    "enregistrements privés. Aucune mention publique de la modération.",
)
async def suspend_publication(
    publication_id: UUID,
    body: PublicationSuspendIn,
    policy: Policy,
    sessions: Sessions,
    key: RequiredKey,
) -> JSONResponse:
    respond = IdempotentResponse(key, _ended)
    moved = await PublicationLifecycleService(sessions).suspend(
        policy, publication_id, body.reason, on_commit=respond
    )
    return respond.response(moved)


@router.post(
    "/publications/{publication_id}/resume",
    status_code=202,
    response_model=PublicationStateOut,
    summary="Reprendre une publication suspendue (DOM-11)",
    description="`Idempotency-Key` obligatoire (`428`). Réservé à l'administrateur de "
    "l'organisation ; tout autre appelant : `404`. Sans corps. `409 "
    "PUBLICATION_INVALID_TRANSITION` hors `suspended`. La publication et sa demande repassent à "
    "`published` sans nouveau contrôle ; le publisher refait la copie publique enregistrée, puis "
    "les pages futures laissées de côté pendant la suspension sont rattrapées.",
)
async def resume_publication(
    publication_id: UUID,
    policy: Policy,
    sessions: Sessions,
    key: RequiredKey,
) -> JSONResponse:
    respond = IdempotentResponse(key, _ended)
    moved = await PublicationLifecycleService(sessions).resume(
        policy, publication_id, on_commit=respond
    )
    return respond.response(moved)


_PLATFORM = (
    " Réservé à `platform_operator`, en contexte de plateforme : sans `X-Organization-Id` "
    "(`422`), second facteur exigé (`403 MFA_REQUIRED`) ; tout autre rôle : `403`. Publication "
    "inconnue ou ni `published` ni `suspended` : `404`. Réponse sans document ni titre."
)


@router.get(
    "/platform/publications",
    response_model=PlatformPublicationOut,
    summary="Trouver une publication en vigueur à modérer (API-11)",
    description="Par le slug de l'organisation et le slug public de la publication, ceux de "
    "l'adresse du portail." + _PLATFORM,
)
async def find_platform_publication(
    policy: PlatformPolicy,
    sessions: Sessions,
    org: Annotated[str, Query(min_length=2, max_length=64, pattern=r"^[a-z0-9-]+$")],
    slug: Annotated[str, Query(min_length=1, max_length=200)],
) -> PlatformPublicationOut:
    target = await PublicationLifecycleService(sessions).find_by_platform(policy, org, slug)
    return PlatformPublicationOut(
        id=target.publication_id, org=org, slug=slug, state=target.state.value
    )


@router.post(
    "/platform/publications/{publication_id}/suspend",
    status_code=202,
    response_model=PublicationStateOut,
    summary="Suspendre une publication par l'exploitant (modération, H-12, API-11)",
    description="`Idempotency-Key` obligatoire (`428`). Corps `{ reason }`, 10 à 1000 caractères "
    "(`422 VALIDATION_ERROR`). `409 PUBLICATION_INVALID_TRANSITION` hors `published`. Mêmes "
    "effets que la suspension par l'administrateur ; journal de l'organisation avec "
    "`via: platform`." + _PLATFORM,
)
async def suspend_platform_publication(
    publication_id: UUID,
    body: PublicationSuspendIn,
    policy: PlatformPolicy,
    sessions: Sessions,
    key: RequiredKey,
) -> JSONResponse:
    respond = IdempotentResponse(key, _ended)
    moved = await PublicationLifecycleService(sessions).suspend_by_platform(
        policy, publication_id, body.reason, on_commit=respond
    )
    return respond.response(moved)


@router.post(
    "/platform/publications/{publication_id}/resume",
    status_code=202,
    response_model=PublicationStateOut,
    summary="Reprendre une publication suspendue, par l'exploitant (API-11)",
    description="`Idempotency-Key` obligatoire (`428`). Sans corps. `409 "
    "PUBLICATION_INVALID_TRANSITION` hors `suspended`. Mêmes effets que la reprise par "
    "l'administrateur ; journal de l'organisation avec `via: platform`." + _PLATFORM,
)
async def resume_platform_publication(
    publication_id: UUID,
    policy: PlatformPolicy,
    sessions: Sessions,
    key: RequiredKey,
) -> JSONResponse:
    respond = IdempotentResponse(key, _ended)
    moved = await PublicationLifecycleService(sessions).resume_by_platform(
        policy, publication_id, on_commit=respond
    )
    return respond.response(moved)


def _overridden(done: OverrideDone) -> StoredResponse:
    return idempotency.render(
        200,
        PublicationCheckOverrideOut(
            id=done.result_id,
            overridden=True,
            overridden_by=done.overridden_by,
            overridden_at=done.overridden_at,
            reason=done.reason,
            request_id=done.request.id,
            request_state=done.request.state.value,
            page_id=done.page_id,
            page_ready=done.page_ready,
        ),
    )


@router.post(
    "/publication-check-results/{result_id}/override",
    status_code=200,
    response_model=PublicationCheckOverrideOut,
    summary="Lever un contrôle incertain (décision humaine, INV-11)",
    description="`Idempotency-Key` obligatoire (`428`). Mêmes droits qu'`authorize` ; tout autre "
    "appelant : `404`. `{ reason }` de 10 à 1000 caractères (`422`). `409 "
    "CHECK_NOT_OVERRIDABLE` (`extensions.reason`) si le résultat n'est pas `uncertain`, n'est pas "
    "bloquant, est déjà levé ou n'est pas de la dernière campagne terminée ; `409 "
    "PUBLICATION_INVALID_TRANSITION` si la demande n'est pas en `needs_correction`. Si la campagne "
    "est alors prête, la demande passe à `ready`, sinon elle reste en `needs_correction`. Pour un "
    "résultat de la campagne d'une page future (E11.7c) : la demande et sa publication doivent "
    "être `published` et la demande ne bouge pas ; si la campagne de la page est alors prête "
    "(`page_ready`), le publisher ajoute la page.",
)
async def override_check_result(
    result_id: UUID,
    body: PublicationCheckOverrideIn,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    key: RequiredKey,
) -> JSONResponse:
    respond = IdempotentResponse(key, _overridden)
    done = await _service(sessions, cursors).override(
        policy, result_id, body.reason, on_commit=respond
    )
    return respond.response(done)


def _policy_out(record: PolicyRecord) -> PublicationPolicyOut:
    rule = record.rule
    return PublicationPolicyOut(
        code=record.code,
        name=record.name_fr,
        family=record.family,
        severity=rule.severity.value,
        rejects_definitively=rule.rejects_definitively,
        is_active=rule.is_active,
        parameters=dict(rule.parameters),
        source=record.source,
        version=record.version,
        global_version=record.global_version,
        can_disable=rule.is_active
        and record.global_rule.is_active
        and record.global_rule.severity is not Severity.BLOCKING,
    )


@router.get(
    "/admin/publication-policies",
    response_model=PublicationPolicyListOut,
    summary="Règles de contrôle qui s'appliquent à l'organisation",
    description="`policy.manage` (administrateur, second facteur). Chaque règle globale, fusionnée "
    "avec la dernière version de l'organisation ; `source` dit d'où vient la règle appliquée.",
)
async def list_policies(policy: Policy, sessions: Sessions) -> PublicationPolicyListOut:
    records = await PolicyService(sessions).list(policy)
    return PublicationPolicyListOut(items=[_policy_out(r) for r in records])


@router.put(
    "/admin/publication-policies/{code}",
    response_model=PublicationPolicyOut,
    summary="Paramétrer une règle de contrôle (nouvelle version, API-12)",
    description="`Idempotency-Key` acceptée. `policy.manage`. Crée la version suivante de la "
    "règle de l'organisation ; `parameters` remplace les précédents (`422` pour un paramètre que "
    "la règle ne lit pas ou hors de 0 à 1). Une règle bloquante ne se désactive pas, une règle "
    "inactive ne s'active pas : `409 POLICY_NOT_WEAKENABLE`. Code inconnu : `404`.",
)
async def set_policy(
    code: str,
    body: PublicationPolicyIn,
    policy: Policy,
    sessions: Sessions,
    key: OptionalKey,
) -> JSONResponse:
    def render(record: PolicyRecord) -> StoredResponse:
        return idempotency.render(200, _policy_out(record))

    respond = IdempotentResponse(key, render)
    record = await PolicyService(sessions).set(
        policy, code, parameters=body.parameters, is_active=body.is_active, on_commit=respond
    )
    return respond.response(record)


def _summary(item: PublicationSummary) -> PublicationSummaryOut:
    row = item.row
    return PublicationSummaryOut(
        id=row.id,
        request_id=row.request_id,
        document_id=row.document_id,
        state=row.state.value,
        public_title=row.public_title,
        public_slug=row.public_slug,
        published_at=row.published_at,
        ended_at=row.ended_at,
        expires_at=row.expires_at,
        public_url=item.public_url,
    )


def _publication_out(detail: PublicationDetail) -> PublicationOut:
    row = detail.row
    summary = _summary(PublicationSummary(row, detail.public_url))
    return PublicationOut(
        **summary.model_dump(),
        license=row.license,
        download_terms=row.download_terms,
        include_future_pages=row.include_future_pages,
        pages=[
            PublicationPageOut(
                page_id=page.page_id,
                number=page.number,
                is_full_page=page.is_full_page,
                published_at=page.published_at,
                withdrawn_at=page.withdrawn_at,
            )
            for page in detail.pages
        ],
        can=PublicationCan(
            update=detail.can.update,
            withdraw=detail.can.withdraw,
            suspend=detail.can.suspend,
            resume=detail.can.resume,
        ),
    )


def _queries(
    sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec, portal: str | None
) -> PublicationQueryService:
    return PublicationQueryService(sessions, cursors, portal_url=portal)


@router.get(
    "/publications",
    response_model=PublicationListOut,
    summary="Publications des documents lisibles",
    description="Les publications des documents que l'appelant peut lire (`document.read`, "
    "H-21), les plus récentes d'abord, filtrables par `document_id` et `state`. Un document "
    "illisible ou d'une autre organisation donne une liste vide. `public_url` seulement pour "
    "une publication en ligne (`published`).",
)
async def list_publications(
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    portal: PortalUrl,
    document_id: Annotated[UUID | None, Query()] = None,
    state: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> PublicationListOut:
    try:
        wanted = None if state is None else PublicationState(state)
    except ValueError:
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("state", "INVALID", "invalid")]
        ) from None
    page = await _queries(sessions, cursors, portal).list(
        policy, document_id=document_id, state=wanted, limit=clamp_limit(limit), cursor=cursor
    )
    return PublicationListOut(
        items=[_summary(item) for item in page.items], next_cursor=page.next_cursor
    )


@router.get(
    "/publications/{publication_id}",
    response_model=PublicationOut,
    summary="Détail d'une publication, ses pages et son lien public",
    description="`404` si l'appelant ne lit pas le document. En-tête `ETag` (version de la "
    "publication). `can` dit ce que l'appelant peut faire : modifier les options (`PATCH`), "
    "retirer, suspendre, reprendre.",
)
async def get_publication(
    publication_id: UUID,
    response: Response,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    portal: PortalUrl,
) -> PublicationOut:
    detail = await _queries(sessions, cursors, portal).get(policy, publication_id)
    response.headers["ETag"] = detail.etag
    return _publication_out(detail)


@router.patch(
    "/publications/{publication_id}",
    response_model=PublicationOut,
    summary="Modifier les options d'une publication en vigueur (If-Match obligatoire)",
    description="Champs envoyés seulement : `expires_at` (dans le futur ; `null` retire "
    "l'échéance), `download_terms`, `include_future_pages`. Publication `published` ou "
    "`suspended`. `428` sans `If-Match`, `412 VERSION_CONFLICT`, `409 "
    "PUBLICATION_INVALID_TRANSITION` si retirée ou expirée, `422 VALIDATION_ERROR`, `404` sans "
    "`publication.authorize` sur le document. La copie publique suit (publisher).",
)
async def update_publication(
    publication_id: UUID,
    body: PublicationUpdateIn,
    response: Response,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    portal: PortalUrl,
    if_match: IfMatch = None,
) -> PublicationOut:
    sent = body.model_dump(exclude_unset=True)
    await PublicationOptionsService(sessions).update(
        policy,
        publication_id,
        if_match=if_match,
        changes={name: sent[name] for name in OPTION_FIELDS if name in sent},
    )
    detail = await _queries(sessions, cursors, portal).get(policy, publication_id)
    response.headers["ETag"] = detail.etag
    return _publication_out(detail)


@router.get(
    "/publications/{publication_id}/history",
    response_model=PublicationHistoryOut,
    summary="Historique d'une publication (R17)",
    description="Les entrées de la plus ancienne à la plus récente, paginées par curseur. `404` "
    "si l'appelant ne lit pas le document. Le motif d'un retrait ou d'une suspension "
    "(`details.reason`) n'est donné qu'à qui peut autoriser la publication du document.",
)
async def get_publication_history(
    publication_id: UUID,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> PublicationHistoryOut:
    page = await _queries(sessions, cursors, None).history(
        policy, publication_id, limit=clamp_limit(limit), cursor=cursor
    )
    return PublicationHistoryOut(
        items=[
            PublicationHistoryEntryOut(
                id=entry.id,
                event=entry.event,
                actor_id=entry.actor_id,
                occurred_at=entry.occurred_at,
                details=dict(entry.details),
            )
            for entry in page.items
        ],
        next_cursor=page.next_cursor,
    )


@router.get(
    "/publication-reports",
    response_model=PublicationReportListOut,
    summary="File des signalements de l'organisation (H-12)",
    description="Réservé à l'administrateur de l'organisation (`publication.report.handle`) ; "
    "tout autre membre reçoit une liste vide. `state` : `open` (par défaut) ou `handled`. Les "
    "plus anciens d'abord, paginés par curseur. Le contact du visiteur n'est jamais rendu.",
)
async def list_publication_reports(
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    state: Annotated[str, Query()] = "open",
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> PublicationReportListOut:
    try:
        wanted = ReportState(state)
    except ValueError:
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("state", "INVALID", "invalid")]
        ) from None
    page = await PublicationReportService(sessions, cursors).list(
        policy, state=wanted, limit=clamp_limit(limit), cursor=cursor
    )
    return PublicationReportListOut(
        items=[
            PublicationReportOut(
                id=row.id,
                publication_id=row.publication_id,
                page_number=row.public_page_number,
                reason=row.reason,
                message=row.message,
                created_at=row.created_at,
                handled_at=row.handled_at,
                handled_by=row.handled_by,
                resolution=row.resolution,
            )
            for row in page.items
        ],
        next_cursor=page.next_cursor,
    )


def _report_resolved(resolved: ReportResolved) -> StoredResponse:
    return idempotency.render(
        200,
        PublicationReportResolvedOut(
            id=resolved.id,
            publication_id=resolved.publication_id,
            action=resolved.action.value,
            handled_at=resolved.handled_at,
            handled_by=resolved.handled_by,
            publication_state=(
                None if resolved.publication_state is None else resolved.publication_state.value
            ),
        ),
    )


@router.post(
    "/publication-reports/{report_id}/resolve",
    response_model=PublicationReportResolvedOut,
    summary="Traiter un signalement (H-12, SEC-16)",
    description="`Idempotency-Key` obligatoire (`428`). Réservé à l'administrateur de "
    "l'organisation ; tout autre appelant : `404`. Corps `{ resolution, action }` : résolution "
    "écrite de 10 à 1000 caractères (`422 VALIDATION_ERROR`), action `none`, `suspend` ou "
    "`withdraw`. Pour `suspend` et `withdraw`, la résolution sert de motif et la publication "
    "change d'état dans la même transaction (`409 PUBLICATION_INVALID_TRANSITION` sinon, le "
    "signalement reste ouvert). Un signalement déjà traité : `409 REPORT_ALREADY_HANDLED`. Le "
    "contact du visiteur est effacé.",
)
async def resolve_publication_report(
    report_id: UUID,
    body: PublicationReportResolveIn,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    key: RequiredKey,
) -> JSONResponse:
    respond = IdempotentResponse(key, _report_resolved)
    resolved = await PublicationReportService(sessions, cursors).resolve(
        policy, report_id, body.resolution, ReportAction(body.action), on_commit=respond
    )
    return respond.response(resolved)
