"""`ingestion.rerun_ocr`: the recognised text made again on request (E6.4; H-20, INV-1, INV-6).

The command queues the archived pages of an organisation (`RecognitionRequests`), the handler runs
as the worker runs it, from the `PageRecognitionRequested` event of the outbox. An engine that is a
later version adds a text and becomes current, the old one is kept; the page, its blocks, its seal
and the archive bucket are the same before and after (⛔ E6). Canary: the text is in no journal
entry and no event.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import kimoko.modules.archiving.events  # noqa: F401 - declares PageArchived before the handlers
from kimoko.core.config import WorkerSettings
from kimoko.core.events import event_class, subscriptions_for
from kimoko.core.handlers import run_handler
from kimoko.core.jobs import JobResources
from kimoko.modules.ingestion import handlers
from kimoko.modules.ingestion.services import recognition
from kimoko.modules.ingestion.services.rerun import RecognitionRequests
from kimoko.worker import module_blueprints
from tests.fixtures.archive_api import (  # noqa: F401 - fixtures
    ArchiveEnv,
    archive_env,
    client,
    people,
)
from tests.fixtures.tenants import ORG_A
from tests.integration.archiving.test_recognize_page import (  # noqa: F401 - fixtures
    _no_files,
    _recognize,
    _seal_state,
    _texts,
    worker_sessions,
)
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker

REQUESTED = event_class("PageRecognitionRequested")
TEXT_CANARY = "canari-e64-texte-relu"


async def _archived(env: ArchiveEnv, document: str | None = None) -> tuple[str, str]:
    return await env.seal_one(document, blocks=[_text(TEXT_CANARY)])


async def _requested(env: ArchiveEnv) -> list[str]:
    rows = await env.rows(
        "SELECT aggregate_id::text AS page FROM app.outbox_event"
        " WHERE event_type = 'PageRecognitionRequested' ORDER BY aggregate_id"
    )
    return [row["page"] for row in rows]


async def _rerun(env: ArchiveEnv, worker_sessions: async_sessionmaker[AsyncSession]) -> int:
    """Run `ingestion.rerun_ocr` for every request of the outbox; how many applied."""
    events = await env.rows(
        "SELECT id FROM app.outbox_event WHERE event_type = 'PageRecognitionRequested'"
        " ORDER BY occurred_at"
    )
    ran = 0
    for event in events:
        ran += await run_handler(
            worker_sessions,
            handler="ingestion.rerun_ocr",
            event=REQUESTED,
            body=handlers.rerun_ocr,
            event_id=str(event["id"]),
            event_type=REQUESTED.event_type,
            organization_id=str(ORG_B),
            resources=JobResources(worker_sessions, settings=cast(WorkerSettings, object())),
        )
    return ran


async def test_a_later_engine_adds_a_current_text_and_the_seal_does_not_move(
    archive_env: ArchiveEnv,
    worker_sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
):
    env = archive_env
    _, page = await _archived(env)
    await _recognize(env, worker_sessions)
    before = await _seal_state(env, page)

    report = await RecognitionRequests(worker_sessions).request(ORG_B)
    assert report.pages == 1
    monkeypatch.setattr(recognition, "ENGINE_VERSION", "2")  # a later version of the engine
    assert await _rerun(env, worker_sessions) == 1

    runs = await _texts(env, page)
    assert [(r["engine_version"], r["is_current"]) for r in runs] == [("1", False), ("2", True)]
    assert {r["plain_text"] for r in runs} == {TEXT_CANARY}
    assert await _seal_state(env, page) == before  # ⛔ E6: the seal and the archive do not move
    updated = await env.rows(
        "SELECT payload->>'engine_version' AS v FROM app.outbox_event"
        " WHERE event_type = 'PageTextUpdated' ORDER BY occurred_at"
    )
    assert [row["v"] for row in updated] == ["1", "2"]  # the search index is told of the new one


async def test_with_the_same_engines_nothing_is_added(
    archive_env: ArchiveEnv, worker_sessions: async_sessionmaker[AsyncSession]
):
    env = archive_env
    _, page = await _archived(env)
    await _recognize(env, worker_sessions)

    await RecognitionRequests(worker_sessions).request(ORG_B)
    await _rerun(env, worker_sessions)

    assert len(await _texts(env, page)) == 1


async def test_asking_twice_asks_twice_but_the_text_is_made_once(
    archive_env: ArchiveEnv,
    worker_sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
):
    env = archive_env
    _, page = await _archived(env)
    await _recognize(env, worker_sessions)
    monkeypatch.setattr(recognition, "ENGINE_VERSION", "2")

    await RecognitionRequests(worker_sessions).request(ORG_B)
    await RecognitionRequests(worker_sessions).request(ORG_B)
    await _rerun(env, worker_sessions)

    assert len(await _texts(env, page)) == 2  # the run of the version 2 exists once


async def test_only_archived_pages_of_the_organisation_are_asked_for(
    archive_env: ArchiveEnv, worker_sessions: async_sessionmaker[AsyncSession]
):
    env = archive_env
    document, first = await _archived(env)
    _, second = await _archived(env, document)
    _, other = await _archived(env)
    await env.complete_page()  # a draft: never asked for

    requests = RecognitionRequests(worker_sessions)
    assert (await requests.request(ORG_A)).pages == 0  # another organisation: none of its pages
    assert await _requested(env) == []

    assert (await requests.request(ORG_B, document_id=UUID(document))).pages == 2
    assert await _requested(env) == sorted([first, second])
    assert other not in await _requested(env)


async def test_one_page_a_limit_and_a_count_without_asking(
    archive_env: ArchiveEnv, worker_sessions: async_sessionmaker[AsyncSession]
):
    env = archive_env
    document, first = await _archived(env)
    await _archived(env, document)
    await _archived(env, document)
    requests = RecognitionRequests(worker_sessions)

    counted = await requests.request(ORG_B, dry_run=True)
    assert (counted.pages, counted.dry_run) == (3, True)
    assert await _requested(env) == []

    assert (await requests.request(ORG_B, page_id=UUID(first))).pages == 1
    assert await _requested(env) == [first]

    assert (await requests.request(ORG_B, limit=2, batch_size=1)).pages == 2
    assert len(await _requested(env)) == 3  # one page was already asked for, two more events


async def test_batches_cover_every_page(
    archive_env: ArchiveEnv, worker_sessions: async_sessionmaker[AsyncSession]
):
    env = archive_env
    document, _ = await _archived(env)
    for _ in range(2):
        await _archived(env, document)
    assert (await RecognitionRequests(worker_sessions).request(ORG_B, batch_size=2)).pages == 3
    assert len(set(await _requested(env))) == 3


async def test_the_journal_and_the_events_carry_identifiers_never_the_text(
    archive_env: ArchiveEnv, worker_sessions: async_sessionmaker[AsyncSession]
):
    env = archive_env
    _, page = await _archived(env)
    await RecognitionRequests(worker_sessions).request(ORG_B)

    (entry,) = await env.rows(
        "SELECT actor_system, object_type, details::text AS details FROM app.audit_log"
        " WHERE operation = 'PAGE_RECOGNITION_REQUESTED'"
    )
    assert (entry["actor_system"], entry["object_type"]) == ("system:recognition-cli", "page")
    assert page in entry["details"]
    (event,) = await env.rows(
        "SELECT payload::text AS payload FROM app.outbox_event"
        " WHERE event_type = 'PageRecognitionRequested'"
    )
    for leaked in (entry["details"], event["payload"]):
        assert TEXT_CANARY not in leaked
    assert page in event["payload"]


async def test_the_worker_loads_the_handler_on_the_ingest_queue():
    list(module_blueprints())
    found: dict[str, Any] = {
        s.handler: s.queue for s in subscriptions_for("PageRecognitionRequested")
    }
    assert found == {"ingestion.rerun_ocr": "ingest"}
