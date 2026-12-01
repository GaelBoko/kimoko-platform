"""Liveness and readiness endpoints (API_SPECIFICATION.md §12)."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi import FastAPI

from kimoko.core.health import ReadinessProbe, health_router


async def _ok() -> None:
    return None


async def _down() -> None:
    raise ConnectionRefusedError("password=hunter2 host=10.0.0.5")


async def _hangs() -> None:
    await asyncio.sleep(10)


def _client(*probes: ReadinessProbe, timeout: float = 2.0) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(health_router(list(probes), timeout=timeout), prefix="/x/v1")
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_health_contacts_no_dependency():
    async with _client(ReadinessProbe("database", _down)) as client:
        response = await client.get("/x/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_ready_when_every_probe_passes():
    async with _client(ReadinessProbe("database", _ok), ReadinessProbe("storage", _ok)) as client:
        response = await client.get("/x/v1/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "storage": "ok"}}


@pytest.mark.parametrize("failing", [_down, _hangs], ids=["raises", "times-out"])
async def test_unavailable_dependency_gives_503_without_detail(failing):
    probes = (ReadinessProbe("database", _ok), ReadinessProbe("storage", failing))
    async with _client(*probes, timeout=0.05) as client:
        response = await client.get("/x/v1/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "checks": {"database": "ok", "storage": "unavailable"},
    }
    # Neither the exception message nor any configuration value is disclosed.
    assert "hunter2" not in response.text
    assert "10.0.0.5" not in response.text
