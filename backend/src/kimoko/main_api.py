"""Private FastAPI application (`kimoko api`, ARCHITECTURE.md §3, API_SPECIFICATION.md §1).

Routes live under `/api/v1`: the proxy forwards `app.<domain>/api/*` unchanged (ADR 0010).
Module routers are mounted here as their epics arrive.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Final

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from kimoko.core import db
from kimoko.core.config import ApiSettings
from kimoko.core.health import database_probe, health_router
from kimoko.core.observability import CorrelationMiddleware
from kimoko.core.problem_handlers import install_problem_handlers

SERVICE: Final = "api"
PREFIX: Final = "/api/v1"


def build_app(engine: AsyncEngine) -> FastAPI:
    """Application around an existing engine (disposed when the application stops)."""

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await engine.dispose()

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
    app.add_middleware(CorrelationMiddleware)
    app.include_router(health_router([database_probe(engine)]), prefix=PREFIX)
    return app


def create_app(settings: ApiSettings) -> FastAPI:
    engine = db.create_engine(
        settings.private_database_url,
        settings.private_database_password_file,
        application_name="kimoko-api",
    )
    return build_app(engine)
