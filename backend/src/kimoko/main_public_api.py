"""Public read-only FastAPI application (`kimoko public-api`, API_SPECIFICATION.md §11).

Never imports `kimoko.modules` (import-linter contract `public-api-isolation`, ADR 0003). It
connects to `kimoko_public` as `public_reader` only (`PublicApiSettings`, INV-3).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Final

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from kimoko.core import db
from kimoko.core.config import PublicApiSettings
from kimoko.core.health import database_probe, health_router
from kimoko.core.observability import CorrelationMiddleware
from kimoko.core.problem_handlers import install_problem_handlers

SERVICE: Final = "public-api"
PREFIX: Final = "/public/v1"


def build_app(engine: AsyncEngine) -> FastAPI:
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
    install_problem_handlers(app)
    app.add_middleware(CorrelationMiddleware)
    # The public bucket probe joins with the public storage client (E11).
    app.include_router(health_router([database_probe(engine)]), prefix=PREFIX)
    return app


def create_app(settings: PublicApiSettings) -> FastAPI:
    engine = db.create_engine(
        settings.public_database_reader_url,
        settings.public_database_reader_password_file,
        application_name="kimoko-public-api",
    )
    return build_app(engine)
