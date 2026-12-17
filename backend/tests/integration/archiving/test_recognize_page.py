"""`ingestion.recognize_page` on a page archived through the API (E6.1a; H-20, INV-1, INV-6).

The job is run as the worker runs it, from the `PageArchived` event of the outbox. Canary: the text
of the page is in `page_text` and nowhere else that is not the page: not in the journal, not in
the events. The page, its seal and the archive bucket are the same before and after (⛔ E6).
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, cast
from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import kimoko.modules.archiving.events  # noqa: F401 - declares PageArchived before the handler
from kimoko.core.config import WorkerSettings
from kimoko.core.db import DbScope, UnitOfWork, create_engine, session_factory
from kimoko.core.events import event_class, subscriptions_for
from kimoko.core.handlers import run_handler
from kimoko.core.jobs import JobResources
from kimoko.modules.ingestion import handlers
from kimoko.modules.ingestion.services import recognition
from kimoko.modules.ingestion.services.recognition import PageRecognition
from kimoko.worker import module_blueprints
from tests.fixtures.archive_api import (  # noqa: F401 - fixtures
    ArchiveEnv,
    archive_env,
    client,
    people,
)
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker

PAGE_ARCHIVED = event_class("PageArchived")
TEXT_CANARY = "canari-e61a-texte-reconnu"


@pytest.fixture
async def worker_sessions(
    archive_env: ArchiveEnv, people: dict[str, UUID]
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    pg = archive_env.pg
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test-recognition",
        pool_size=2,
    )
    yield session_factory(engine)
    await engine.dispose()


async def _archived(env: ArchiveEnv) -> str:
    """A page of Ben archived through the API, with a text block holding the canary."""
    _, page = await env.seal_one(blocks=[_text(TEXT_CANARY)])
    return page


@pytest.fixture(autouse=True)
def _no_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """The text blocks of these pages need neither the store nor the key service nor a PDF reader
    (the PDF blocks have their own test, `test_recognize_pdf.py`)."""
    monkeypatch.setattr(handlers, "object_store", lambda _: object())
    monkeypatch.setattr(handlers, "key_provider", lambda _: object())
    monkeypatch.setattr(handlers, "_extractor", lambda: object())
    monkeypatch.setattr(handlers, "_transcriber", lambda _: object())


async def _recognize(env: ArchiveEnv, worker_sessions: async_sessionmaker[AsyncSession]) -> int:
    """Run `ingestion.recognize_page` for every `PageArchived` of the outbox; how many applied."""
    events = await env.rows(
        "SELECT id FROM app.outbox_event WHERE event_type = 'PageArchived' ORDER BY occurred_at"
    )
    ran = 0
    for event in events:
        ran += await run_handler(
            worker_sessions,
            handler="ingestion.recognize_page",
            event=PAGE_ARCHIVED,
            body=handlers.recognize_page,
            event_id=str(event["id"]),
            event_type=PAGE_ARCHIVED.event_type,
            organization_id=str(ORG_B),
            resources=JobResources(worker_sessions, settings=cast(WorkerSettings, object())),
        )
    return ran


async def _texts(env: ArchiveEnv, page: str) -> list[Any]:
    return await env.rows(
        "SELECT engine, engine_version, is_current, plain_text, quality_score"
        " FROM app.page_text WHERE page_id = $1 ORDER BY created_at",
        UUID(page),
    )


async def _seal_state(env: ArchiveEnv, page: str) -> tuple[Any, ...]:
    """Everything the seal rests on: the page, its blocks, its seal and the archive objects."""
    page_id = UUID(page)
    queries = (
        (
            "SELECT state::text, number, sealed_hash, archival_file_id FROM app.page WHERE id = $1",
            (page_id,),
        ),
        (
            "SELECT id, position, type::text, text_content::text, text_plain, file_id"
            " FROM app.block WHERE page_id = $1 ORDER BY position",
            (page_id,),
        ),
        (
            "SELECT manifest_file_id, manifest_sha256, sealed_at FROM app.page_seal"
            " WHERE page_id = $1",
            (page_id,),
        ),
        (
            "SELECT id, object_key, sha256, size_bytes FROM app.file_object"
            " WHERE bucket = 'archive' ORDER BY id",
            (),
        ),
    )
    state = []
    for sql, args in queries:
        state.append(tuple(tuple(row) for row in await env.rows(sql, *args)))
    return tuple(state)


async def test_the_text_of_an_archived_page_is_recorded_as_its_current_text(
    archive_env: ArchiveEnv, worker_sessions: async_sessionmaker[AsyncSession]
):
    env = archive_env
    page = await _archived(env)
    before = await _seal_state(env, page)

    assert await _recognize(env, worker_sessions) == 1

    (row,) = await _texts(env, page)
    assert (row["engine"], row["engine_version"], row["is_current"]) == ("native-text", "1", True)
    assert row["plain_text"] == TEXT_CANARY
    assert row["quality_score"] == 1.0
    # ⛔ E6, H-20, INV-1: the seal and the archive do not move.
    assert await _seal_state(env, page) == before


async def test_the_same_event_is_handled_once_and_the_service_adds_nothing_twice(
    archive_env: ArchiveEnv, worker_sessions: async_sessionmaker[AsyncSession]
):
    env = archive_env
    page = await _archived(env)
    assert await _recognize(env, worker_sessions) == 1
    assert await _recognize(env, worker_sessions) == 0  # the claim of the event is already there

    async with UnitOfWork(worker_sessions, DbScope.for_organization(ORG_B)) as uow:
        assert await PageRecognition().recognize(uow, ORG_B, UUID(page)) == 0  # run recorded
    assert len(await _texts(env, page)) == 1


async def test_the_journal_and_the_events_carry_identifiers_never_the_text(
    archive_env: ArchiveEnv, worker_sessions: async_sessionmaker[AsyncSession]
):
    env = archive_env
    page = await _archived(env)
    await _recognize(env, worker_sessions)

    (entry,) = await env.rows(
        "SELECT actor_system, object_type, details::text AS details FROM app.audit_log"
        " WHERE operation = 'PAGE_TEXT_RECORDED'"
    )
    assert (entry["actor_system"], entry["object_type"]) == ("system:recognition", "page_text")
    assert page in entry["details"]
    (event,) = await env.rows(
        "SELECT payload::text AS payload FROM app.outbox_event WHERE event_type = 'PageTextUpdated'"
    )
    for leaked in (entry["details"], event["payload"]):
        assert TEXT_CANARY not in leaked
    assert "native-text" in event["payload"]


async def test_a_new_run_becomes_current_and_the_old_one_is_kept(
    archive_env: ArchiveEnv,
    worker_sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
):
    env = archive_env
    page = await _archived(env)
    await _recognize(env, worker_sessions)
    before = await _seal_state(env, page)

    monkeypatch.setattr(recognition, "ENGINE_VERSION", "2")  # a later version of the extractor
    async with UnitOfWork(worker_sessions, DbScope.for_organization(ORG_B)) as uow:
        assert await PageRecognition().recognize(uow, ORG_B, UUID(page)) == 1

    runs = await _texts(env, page)
    assert [(r["engine_version"], r["is_current"]) for r in runs] == [("1", False), ("2", True)]
    assert await _seal_state(env, page) == before


async def test_a_draft_has_no_recognised_text(
    archive_env: ArchiveEnv, worker_sessions: async_sessionmaker[AsyncSession]
):
    env = archive_env
    _, draft = await env.complete_page(blocks=[_text(TEXT_CANARY)])
    async with UnitOfWork(worker_sessions, DbScope.for_organization(ORG_B)) as uow:
        assert await PageRecognition().recognize(uow, ORG_B, UUID(draft)) == 0
    assert await _texts(env, draft) == []


async def test_the_worker_loads_the_handler_on_the_ingest_queue_after_the_events():
    list(module_blueprints())
    found = {s.handler: s.queue for s in subscriptions_for("PageArchived")}
    assert found["ingestion.recognize_page"] == "ingest"
