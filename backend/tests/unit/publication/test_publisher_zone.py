"""Opening the public zone from `PublisherSettings`, and its check at the worker's start-up.

E11.3a; ARCHITECTURE.md §3.3: `worker-publisher` stops at start-up rather than take publication
jobs it could not finish. No database nor bucket is reached here (fakes); the real check runs in
`tests/integration/publication/test_publisher_public_zone.py`.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from kimoko import worker
from kimoko.core.config import PublisherSettings, WorkerSettings, load
from kimoko.modules.publication.publisher.cache import HttpCachePurger, NullCachePurger
from kimoko.modules.publication.publisher.zone import open_public_zone

ENV_EXAMPLE = Path(__file__).resolve().parents[4] / "infra" / "compose" / ".env.example"
_VARIABLE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")


@pytest.fixture
def publisher_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """.env.example with every /run/secrets/x pointing to a temporary file."""
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        match = _VARIABLE.match(line.strip())
        if not match:
            continue
        name, value = match.groups()
        if value.startswith("/run/secrets/"):
            secret = tmp_path / value.rsplit("/", 1)[1]
            secret.write_text(f"fictive-{secret.name}\n", encoding="utf-8")
            value = str(secret)
        monkeypatch.setenv(name, value)
    return tmp_path


async def test_without_a_purge_url_the_zone_only_logs_the_purge(publisher_env: Path):
    settings = load(PublisherSettings)
    assert settings.public_cache_purge_url is None  # empty in .env.example
    zone = open_public_zone(settings)
    try:
        assert isinstance(zone.purger, NullCachePurger)
        assert zone.bucket.name == settings.kimoko_storage_bucket_public
        # The engine is the writer's, on the public base, never the private one.
        assert zone.engine.url.username == "publisher_writer"
        assert zone.engine.url.database == "kimoko_public"
        assert zone.engine.url.password == "fictive-public_database_writer_password"
    finally:
        await zone.close()


async def test_with_a_purge_url_the_zone_posts_to_it(
    publisher_env: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("PUBLIC_CACHE_PURGE_URL", "http://proxy:2019/purge")
    zone = open_public_zone(load(PublisherSettings))
    try:
        assert isinstance(zone.purger, HttpCachePurger)
    finally:
        await zone.close()


class _FakeZone:
    def __init__(self, calls: list[str], *, fail: bool = False) -> None:
        self._calls = calls
        self._fail = fail

    async def check(self) -> None:
        self._calls.append("check")
        if self._fail:
            raise RuntimeError("the public zone must be opened as publisher_writer")

    async def close(self) -> None:
        self._calls.append("close")


class _FakeEngine:
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    async def dispose(self) -> None:
        self._calls.append("dispose")


class _FakeApp:
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    @contextlib.asynccontextmanager
    async def open_async(self) -> AsyncIterator[None]:
        self._calls.append("open_app")
        yield

    async def run_worker_async(self, **_: Any) -> None:
        self._calls.append("run_jobs")


def _patch(monkeypatch: pytest.MonkeyPatch, calls: list[str], *, fail: bool = False) -> None:
    monkeypatch.setattr(worker.db, "create_engine", lambda *a, **k: _FakeEngine(calls))
    monkeypatch.setattr(worker, "create_app", lambda *a, **k: _FakeApp(calls))
    monkeypatch.setattr(worker, "open_public_zone", lambda *a, **k: _FakeZone(calls, fail=fail))

    @contextlib.asynccontextmanager
    async def no_heartbeat() -> AsyncIterator[None]:
        yield

    monkeypatch.setattr(worker.heartbeat, "beating", no_heartbeat)


async def test_the_publisher_checks_the_zone_before_taking_jobs_and_closes_it(
    publisher_env: Path, monkeypatch: pytest.MonkeyPatch
):
    calls: list[str] = []
    _patch(monkeypatch, calls)
    plan = worker.WorkerPlan("worker-publisher", ("publication",), load(PublisherSettings))
    await worker.run(plan)
    assert calls == ["check", "open_app", "run_jobs", "close", "dispose"]


async def test_a_publisher_that_cannot_write_takes_no_job(
    publisher_env: Path, monkeypatch: pytest.MonkeyPatch
):
    calls: list[str] = []
    _patch(monkeypatch, calls, fail=True)
    plan = worker.WorkerPlan("worker-publisher", ("publication",), load(PublisherSettings))
    with pytest.raises(RuntimeError, match="publisher_writer"):
        await worker.run(plan)
    assert calls == ["check", "close", "dispose"]


async def test_another_worker_never_opens_the_public_zone(
    publisher_env: Path, monkeypatch: pytest.MonkeyPatch
):
    calls: list[str] = []
    _patch(monkeypatch, calls)

    def forbidden(*_: object, **__: object) -> None:
        raise AssertionError("only worker-publisher opens the public zone")

    monkeypatch.setattr(worker, "open_public_zone", forbidden)
    plan = worker.WorkerPlan("worker-ingest", ("ingest",), load(WorkerSettings))
    await worker.run(plan)
    assert calls == ["open_app", "run_jobs", "dispose"]
