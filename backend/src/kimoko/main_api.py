"""Private FastAPI application (`kimoko api`, ARCHITECTURE.md §3, API_SPECIFICATION.md §1).

Routes live under `/api/v1`: the proxy forwards `app.<domain>/api/*` unchanged (ADR 0010).
Module routers are mounted here as their epics arrive.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib import metadata
from typing import Final

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from kimoko.core import db
from kimoko.core.body_limit import BodyLimitMiddleware
from kimoko.core.config import ApiSettings, secret_lines
from kimoko.core.health import ReadinessProbe, database_probe, health_router
from kimoko.core.idempotency import install_idempotency
from kimoko.core.observability import CorrelationMiddleware
from kimoko.core.pagination import CursorCodec
from kimoko.core.problem_handlers import install_problem_handlers
from kimoko.core.security.access import PolicyRegistry
from kimoko.core.security.action_tokens import ActionTokens
from kimoko.core.security.tokens import TokenSettings, TokenVerifier
from kimoko.modules.admin.api import register_policies as register_admin_policies
from kimoko.modules.admin.router import router as admin_router
from kimoko.modules.archiving.api import (
    PageArchiveService,
    PageSealer,
    RecordedSeals,
    RecordedWithdrawals,
    VeraPdfValidator,
    WeasyPrintRenderer,
)
from kimoko.modules.archiving.api import register_policies as register_archiving_policies
from kimoko.modules.archiving.export_router import router as export_router
from kimoko.modules.archiving.router import router as archiving_router
from kimoko.modules.archiving.withdrawal_router import router as withdrawal_router
from kimoko.modules.documents.api import register_policies as register_documents_policies
from kimoko.modules.documents.consents_router import router as consents_router
from kimoko.modules.documents.guests_router import router as guests_router
from kimoko.modules.documents.router import router as documents_router
from kimoko.modules.documents.sources_router import router as sources_router
from kimoko.modules.identity.api import (
    IdentityProvider,
    KeycloakAdminClient,
    KeycloakAdminSettings,
)
from kimoko.modules.identity.router import router as identity_router
from kimoko.modules.ingestion.api import OwnUploads
from kimoko.modules.ingestion.api import register_policies as register_ingestion_policies
from kimoko.modules.ingestion.router import router as ingestion_router
from kimoko.modules.publication.api import register_policies as register_publication_policies
from kimoko.modules.publication.router import router as publication_router
from kimoko.modules.search.router import router as search_router
from kimoko.modules.storage import api as storage
from kimoko.modules.storage.api import KeyProvider, ObjectStore
from kimoko.modules.storage.router import router as storage_router

SERVICE: Final = "api"
PREFIX: Final = "/api/v1"


def build_app(
    engine: AsyncEngine,
    *,
    verifier: TokenVerifier | None = None,
    http: httpx.AsyncClient | None = None,
    identity_provider: IdentityProvider | None = None,
    cursors: CursorCodec | None = None,
    object_store: ObjectStore | None = None,
    key_provider: KeyProvider | None = None,
    page_archive: PageArchiveService | None = None,
    renderer: WeasyPrintRenderer | None = None,
    portal_url: str | None = None,
    action_tokens: ActionTokens | None = None,
) -> FastAPI:
    """Application around an existing engine and, once wired, the token verifier.

    The engine and the HTTP client of the verifier are closed when the application stops.
    """

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        warm_up: asyncio.Task[None] | None = None
        if renderer is not None:  # a cold render takes 4 to 8 s of the 10 s allowed (E5.2b)
            warm_up = asyncio.create_task(_warm_up(renderer))
        try:
            yield
        finally:
            if warm_up is not None:
                warm_up.cancel()
            if renderer is not None:
                renderer.close()
            await engine.dispose()
            if http is not None:
                await http.aclose()

    # No interactive documentation or schema endpoint: the contract is published in
    # contracts/openapi-private.json (`kimoko openapi`).
    app = FastAPI(
        title="Kimoko API",
        version="1",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    install_problem_handlers(app)
    install_idempotency(app)  # replays of `Idempotency-Key` (E2.5)
    app.add_middleware(BodyLimitMiddleware)  # 1 MiB (SEC-11); inside the correlation
    app.add_middleware(CorrelationMiddleware)
    app.state.sessions = db.session_factory(engine)  # authenticated_user (identity, E1.2c)
    # Rules of the modules (`policies.py`), registered as their epics arrive (E1.3).
    app.state.policies = PolicyRegistry()
    register_admin_policies(app.state.policies)  # audit.verify (E2.2b)
    register_ingestion_policies(app.state.policies)  # uploads (E3.3b)
    register_documents_policies(app.state.policies)  # document.read/update (E4.2)
    register_publication_policies(app.state.policies)  # publication.request (E10.2a)
    register_archiving_policies(app.state.policies)  # page.withdraw.* (E12.4a)
    app.state.uploaded_files = OwnUploads()  # own files (documents, E4.4)
    app.state.page_seals = RecordedSeals()  # seal of a page read (documents, E5.9)
    app.state.page_withdrawals = RecordedWithdrawals()  # withdrawn page read (documents, E12.4b3)
    if object_store is not None:  # uploads (storage, E3.3b)
        app.state.object_store = object_store
    if key_provider is not None:  # file downloads (storage, E3.5)
        app.state.key_provider = key_provider
    if page_archive is not None:  # archiving preview (archiving, E5.3)
        app.state.page_archive = page_archive
    if action_tokens is not None:  # download link of an export (archiving, E13.4b)
        app.state.action_tokens = action_tokens
    if cursors is not None:  # signed pagination cursors (API_SPECIFICATION.md §6)
        app.state.cursors = cursors
    if portal_url is not None:  # public link of a publication (publication, E12.1c1)
        app.state.portal_url = portal_url
    if identity_provider is not None:  # accounts and mfa-required group (identity, E1.5c)
        app.state.identity_provider = identity_provider
    probes = [database_probe(engine)]
    if verifier is not None:
        app.state.token_verifier = verifier
        probes.append(ReadinessProbe("jwks", verifier.ensure_keys))
    app.include_router(health_router(probes), prefix=PREFIX)
    app.include_router(identity_router, prefix=PREFIX)  # /me, /organizations (E1.5)
    app.include_router(admin_router, prefix=PREFIX)  # /audit:verify, /platform/audit (E2.2b)
    app.include_router(ingestion_router, prefix=PREFIX)  # /uploads (E3.3b)
    app.include_router(documents_router, prefix=PREFIX)  # /documents (E4.2)
    app.include_router(archiving_router, prefix=PREFIX)  # /pages/{id}/archive:preview (E5.3)
    app.include_router(withdrawal_router, prefix=PREFIX)  # /withdrawal-requests (E12.4a)
    app.include_router(export_router, prefix=PREFIX)  # /documents/{id}/exports (E13.4b)
    app.include_router(sources_router, prefix=PREFIX)  # /sources (E4.5)
    app.include_router(consents_router, prefix=PREFIX)  # /consents (E4.5)
    app.include_router(guests_router, prefix=PREFIX)  # /documents/{id}/members (E4.6)
    app.include_router(search_router, prefix=PREFIX)  # /search (E9.2)
    app.include_router(publication_router, prefix=PREFIX)  # /publication-requests (E10.2b)
    app.include_router(storage_router, prefix=PREFIX)  # /files/content/{token} (E3.5)
    return app


def create_app(settings: ApiSettings) -> FastAPI:
    engine = db.create_engine(
        settings.private_database_url,
        settings.private_database_password_file,
        application_name="kimoko-api",
    )
    http = httpx.AsyncClient(follow_redirects=False)
    verifier = TokenVerifier(
        TokenSettings(
            issuer=str(settings.oidc_issuer).rstrip("/"),
            audience=settings.oidc_audience,
            jwks_url=str(settings.oidc_jwks_url),
            jwks_cache_seconds=settings.oidc_jwks_cache_seconds,
            mfa_acr_values=settings.oidc_mfa_acr_values,
        ),
        http,
    )
    tokens = ActionTokens(secret_lines(settings.action_token_hmac_key_file))
    store = storage.object_store(settings)
    provider = storage.key_provider(settings)
    renderer = WeasyPrintRenderer(
        workers=settings.preview_pool_size, timeout_seconds=settings.preview_timeout_seconds
    )
    page_archive = PageArchiveService(
        db.session_factory(engine),
        store=store,
        keys=storage.OrganizationKeys(provider),
        downloads=storage.FileDownloads(store, storage.OrganizationKeys(provider)),
        renderer=renderer,
        validator=VeraPdfValidator(concurrency=settings.preview_pool_size),
        tokens=tokens,
        sealer=PageSealer(
            store=store,
            provider=provider,
            software_version=metadata.version("kimoko"),  # written in every manifest (§6.6)
            renderer=f"weasyprint-{metadata.version('weasyprint')}",
        ),
        max_page_bytes=settings.archive_max_page_bytes,
        timeout_seconds=settings.preview_timeout_seconds,
    )
    return build_app(
        engine,
        verifier=verifier,
        http=http,
        identity_provider=keycloak_admin(settings, http),
        cursors=CursorCodec(secret_lines(settings.cursor_hmac_key_file)),
        object_store=store,
        key_provider=provider,
        page_archive=page_archive,
        renderer=renderer,
        portal_url=str(settings.kimoko_public_url),
        action_tokens=tokens,
    )


def keycloak_admin(settings: ApiSettings, http: httpx.AsyncClient) -> KeycloakAdminClient:
    """The identity provider of the API and of `kimoko bootstrap` (E1.5c)."""
    return KeycloakAdminClient(
        KeycloakAdminSettings(
            base_url=str(settings.keycloak_admin_url),
            realm=settings.keycloak_admin_realm,
            client_id=settings.keycloak_admin_client_id,
            client_secret=settings.keycloak_admin_client_secret_file,
        ),
        http,
    )


async def _warm_up(renderer: WeasyPrintRenderer) -> None:
    """Best effort: a failure only means the first preview is slower."""
    with contextlib.suppress(Exception):
        await renderer.warm_up()
