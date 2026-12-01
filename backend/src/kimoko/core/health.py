"""Liveness and readiness endpoints (API_SPECIFICATION.md §12, DEPLOYMENT.md §5).

- `GET <prefix>/health`: the process answers; no dependency is contacted.
- `GET <prefix>/ready`: every registered probe succeeds, otherwise `503`.

Responses carry no dependency version, configuration value or error message: only the name of
each probe and `ok` / `unavailable`. A probe that raises or exceeds its timeout is
`unavailable`; the exception type alone is logged (SEC-06).

E0 registers the database probe of each service. The storage, JWKS and OpenBao probes of the
private API are added by the modules that own those clients (E1 identity, E3 storage, E5 keys).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Final, Literal

import structlog
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

_log = structlog.get_logger("kimoko.health")

PROBE_TIMEOUT_SECONDS: Final = 2.0


@dataclass(frozen=True)
class ReadinessProbe:
    """A named dependency check; `check` raises when the dependency is unreachable."""

    name: str
    check: Callable[[], Awaitable[None]]


class HealthStatus(BaseModel):
    status: Literal["ok"]


class ReadinessStatus(BaseModel):
    status: Literal["ok", "unavailable"]
    checks: dict[str, Literal["ok", "unavailable"]]


def database_probe(engine: AsyncEngine, name: str = "database") -> ReadinessProbe:
    async def check() -> None:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    return ReadinessProbe(name, check)


async def _run(probe: ReadinessProbe, limit: float) -> bool:
    try:
        async with asyncio.timeout(limit):
            await probe.check()
    except Exception as exc:
        _log.warning("readiness_probe_failed", probe=probe.name, exception_type=type(exc).__name__)
        return False
    return True


def health_router(
    probes: Sequence[ReadinessProbe], *, timeout: float = PROBE_TIMEOUT_SECONDS
) -> APIRouter:
    router = APIRouter(tags=["health"])

    @router.get("/health", response_model=HealthStatus)
    async def health() -> HealthStatus:
        return HealthStatus(status="ok")

    @router.get(
        "/ready",
        response_model=ReadinessStatus,
        responses={503: {"model": ReadinessStatus}},
    )
    async def ready() -> JSONResponse:
        results = await asyncio.gather(*(_run(probe, timeout) for probe in probes))
        checks: dict[str, Literal["ok", "unavailable"]] = {
            probe.name: "ok" if passed else "unavailable"
            for probe, passed in zip(probes, results, strict=True)
        }
        healthy = all(results)
        body = ReadinessStatus(status="ok" if healthy else "unavailable", checks=checks)
        return JSONResponse(body.model_dump(), status_code=200 if healthy else 503)

    return router
