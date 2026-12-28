"""Public read-only FastAPI application (`kimoko public-api`, API_SPECIFICATION.md §10).

Never imports `kimoko.modules` (import-linter contract `public-api-isolation`, ADR 0003). It
connects to `kimoko_public` as `public_reader` only and reads the bucket `public` with its reader
account (`PublicApiSettings`, INV-3): no private variable reaches it.

The entry point builds what `public_api` may not import itself (`public-api-subset`): the
sessions, the cursor signer (`core.pagination`), the problem handlers and the rate limits
(`core.rate_limit`, ADR 0074); the routers reach them through `app.state`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Final

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.types import ASGIApp, Receive, Scope, Send

from kimoko.core import db
from kimoko.core.config import PublicApiSettings, RateLimits, secret_lines
from kimoko.core.health import ReadinessProbe, database_probe, health_router
from kimoko.core.observability import CorrelationMiddleware
from kimoko.core.pagination import CursorCodec, CursorPosition
from kimoko.core.problem_handlers import install_problem_handlers
from kimoko.core.rate_limit import FixedWindowLimiter, RateLimitMiddleware, RateRule, parse_rate
from kimoko.public_api.bucket import PublicReaderBucket
from kimoko.public_api.dependencies import PREFIX, CursorValue, PublicLinks
from kimoko.public_api.oai_protocol import Repository
from kimoko.public_api.report_challenge import ReportChallenges
from kimoko.public_api.routers import oai, pages, publications, reports, search

SERVICE: Final = "public-api"
__all__ = ["PREFIX", "SERVICE", "build_app", "create_app", "rate_rules"]


class _Cursors:
    """`public_api.dependencies.CursorSigner` over the codec of `core.pagination`."""

    def __init__(self, codec: CursorCodec) -> None:
        self._codec = codec

    def encode(self, scope: str, after: Sequence[CursorValue]) -> str:
        return self._codec.encode(CursorPosition(scope=scope, after=tuple(after)))

    def decode(self, cursor: str, scope: str) -> tuple[CursorValue, ...]:
        position = self._codec.decode(cursor, scope=scope)
        return tuple(v if isinstance(v, str | int) or v is None else str(v) for v in position.after)


def rate_rules(limits: RateLimits) -> list[RateRule]:
    """API_SPECIFICATION.md §10.4: search first (more specific), then every other `GET`; the
    reports (`POST`, E12.2a) have their own limit."""
    return [
        RateRule(
            f"{PREFIX}{reports.REPORTS_PATH}",
            FixedWindowLimiter(parse_rate(limits.public_reports)),
            methods=frozenset({"POST"}),
        ),
        RateRule(f"{PREFIX}/search", FixedWindowLimiter(parse_rate(limits.public_search))),
        RateRule(PREFIX, FixedWindowLimiter(parse_rate(limits.public_get))),
        RateRule(
            oai.OAI_PATH,
            FixedWindowLimiter(parse_rate(limits.oai)),
            methods=frozenset({"GET", "HEAD", "POST"}),
        ),
    ]


def public_reader_bucket(settings: PublicApiSettings) -> PublicReaderBucket:
    return PublicReaderBucket(
        endpoint=str(settings.s3_endpoint).rstrip("/"),
        presign_endpoint=str(settings.s3_presign_endpoint).rstrip("/"),
        bucket=settings.kimoko_storage_bucket_public,
        access_key=settings.s3_public_reader_access_key_file.get_secret_value().strip(),
        secret_key=settings.s3_public_reader_secret_key_file.get_secret_value().strip(),
    )


class _ScopedCors:
    """CORS by path (API_SPECIFICATION.md §2; SECURITY_MODEL.md §13.5; E12.2a1, ADR 0086).

    Every route: `GET` from any origin, no cookie read nor set (§3.2). `POST /reports` only: the
    portal's origin alone, `POST` alone; without a portal URL, no origin at all. The route checks
    the `Origin` header again, for clients that skip the preflight.
    """

    def __init__(self, app: ASGIApp, *, reports_path: str, portal_origin: str | None) -> None:
        self._reports_path = reports_path
        self._open = CORSMiddleware(
            app, allow_origins=["*"], allow_methods=["GET"], allow_credentials=False
        )
        self._reports = CORSMiddleware(
            app,
            allow_origins=[] if portal_origin is None else [portal_origin],
            allow_methods=["POST"],
            allow_headers=["Content-Type"],
            allow_credentials=False,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] == self._reports_path:
            await self._reports(scope, receive, send)
        else:
            await self._open(scope, receive, send)


def build_app(
    engine: AsyncEngine,
    *,
    cursors: CursorCodec | None = None,
    rate_limits: RateLimits | None = None,
    bucket: PublicReaderBucket | None = None,
    portal_url: str | None = None,
    oai_repository: Repository | None = None,
    report_challenges: ReportChallenges | None = None,
) -> FastAPI:
    """Application around an existing engine (disposed when the application stops)."""

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="Kimoko API publique",
        version="1",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.public_sessions = db.session_factory(engine)
    if cursors is not None:
        app.state.public_cursors = _Cursors(cursors)
    if bucket is not None:
        app.state.public_bucket = bucket
    if portal_url is not None:
        app.state.public_links = PublicLinks(portal_url)
    if oai_repository is not None:
        app.state.oai_repository = oai_repository
    if report_challenges is not None:
        app.state.report_challenges = report_challenges
    probes = [database_probe(engine)]
    if bucket is not None:
        probes.append(ReadinessProbe("bucket", bucket.check))
    install_problem_handlers(app)
    app.add_middleware(
        _ScopedCors,
        reports_path=f"{PREFIX}{reports.REPORTS_PATH}",
        portal_origin=None if portal_url is None else PublicLinks(portal_url).origin,
    )
    if rate_limits is not None:
        app.add_middleware(RateLimitMiddleware, rules=rate_rules(rate_limits))
    app.add_middleware(CorrelationMiddleware)
    app.include_router(health_router(probes), prefix=PREFIX)
    app.include_router(publications.router, prefix=PREFIX)
    app.include_router(pages.router, prefix=PREFIX)
    app.include_router(search.router, prefix=PREFIX)
    app.include_router(reports.router, prefix=PREFIX)
    app.include_router(oai.router)  # `/oai`, outside `/public/v1` (API_SPECIFICATION.md §11)
    return app


def create_app(settings: PublicApiSettings) -> FastAPI:
    engine = db.create_engine(
        settings.public_database_reader_url,
        settings.public_database_reader_password_file,
        application_name="kimoko-public-api",
    )
    return build_app(
        engine,
        cursors=CursorCodec(secret_lines(settings.cursor_hmac_key_file)),
        rate_limits=settings.rate_limits,
        bucket=public_reader_bucket(settings),
        portal_url=str(settings.kimoko_public_url),
        oai_repository=Repository(
            name=settings.kimoko_oai_repository_name,
            base_url=str(settings.kimoko_public_url).rstrip("/") + oai.OAI_PATH,
            admin_email=settings.kimoko_oai_admin_email,
        ),
        # API-18 (ADR 0086): the cursor key, separated by its context (`report_challenge`).
        report_challenges=ReportChallenges(secret_lines(settings.report_challenge_key_file)),
    )
