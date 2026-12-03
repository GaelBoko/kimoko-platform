"""Outbox dispatcher on the real database, role `app_rw` (E2.3b; ARCHITECTURE.md §9.2, DB-21).

Jobs deferred and `dispatched_at` set in one transaction, each event distributed once even with
concurrent dispatchers, a failing event isolated, purges limited to what §13.6 allows, and the
whole chain through real Procrastinate workers: NOTIFY -> dispatcher -> handler job.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

import asyncpg
import procrastinate
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import dispatcher, jobs
from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.dispatcher import OutboxDispatcher, OutboxListener, OutboxPurger
from kimoko.core.events import (
    DomainEvent,
    Outbox,
    Subscription,
    subscribe,
    unsubscribe_all,
)
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

ORG = UUID("0193a1b2-0000-7000-8000-000000000db1")
AGGREGATE = UUID("0193a1b2-0000-7000-8000-000000000db2")
SYSTEM = AuditActor.system_actor("system:test")
outbox = Outbox()


@dataclass(frozen=True, kw_only=True, slots=True)
class DispatchSampleDone(DomainEvent):
    event_type: ClassVar[str] = "DispatchSampleDone"
    aggregate_type: ClassVar[str] = "sample"
    aggregate_field: ClassVar[str] = "sample_id"

    sample_id: UUID


@dataclass(frozen=True, kw_only=True, slots=True)
class DispatchSampleBroken(DomainEvent):
    event_type: ClassVar[str] = "DispatchSampleBroken"
    aggregate_type: ClassVar[str] = "sample"
    aggregate_field: ClassVar[str] = "sample_id"

    sample_id: UUID


@dataclass(frozen=True, kw_only=True, slots=True)
class DispatchSampleIgnored(DomainEvent):
    event_type: ClassVar[str] = "DispatchSampleIgnored"
    aggregate_type: ClassVar[str] = "sample"
    aggregate_field: ClassVar[str] = "sample_id"

    sample_id: UUID


DONE = DispatchSampleDone(sample_id=AGGREGATE)
TWO_HANDLERS = (
    Subscription("DispatchSampleDone", "search.index_page", "default"),
    Subscription("DispatchSampleDone", "publication.on_page_archived", "publication"),
)


def _subscriptions(event_type: str) -> tuple[Subscription, ...]:
    if event_type == "DispatchSampleBroken":
        raise LookupError("subscription registry broken")
    return TWO_HANDLERS if event_type == "DispatchSampleDone" else ()


@pytest.fixture
async def org(kimoko_postgres_at_head: KimokoPostgres, sessions: object) -> UUID:
    conn = await owner_connection(kimoko_postgres_at_head)
    try:
        await conn.execute(
            "INSERT INTO app.organization (id, slug, name, hosting_country)"
            " VALUES ($1, 'dispatch-a', 'Organisation A', 'CG')",
            ORG,
        )
    finally:
        await conn.close()
    return ORG


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    try:
        yield conn
    finally:
        await conn.close()


async def _add(sessions: async_sessionmaker[AsyncSession], org: UUID, *events: DomainEvent) -> None:
    async with UnitOfWork(sessions, DbScope.for_organization(org)) as uow:
        for event in events:
            await outbox.add(uow, SYSTEM, event)


async def _jobs(conn: asyncpg.Connection, task: str | None = None) -> list[asyncpg.Record]:
    rows = await conn.fetch(
        "SELECT queue_name, task_name, args, status::text AS status"
        " FROM procrastinate.procrastinate_jobs ORDER BY id"
    )
    return [row for row in rows if task is None or row["task_name"] == task]


async def test_each_subscriber_gets_a_job_and_the_event_is_marked_dispatched(
    sessions: async_sessionmaker[AsyncSession], org: UUID, app_rw: asyncpg.Connection
):
    await _add(sessions, org, DONE)
    async with UnitOfWork(sessions, DbScope.for_platform()) as uow:
        await outbox.add(uow, SYSTEM, DispatchSampleIgnored(sample_id=AGGREGATE))  # no subscriber
    report = await OutboxDispatcher(sessions, subscriptions=_subscriptions).run()
    assert (report.dispatched, report.jobs, report.failed) == (2, 2, 0)
    [event_id] = await app_rw.fetchval(
        "SELECT array_agg(id) FROM app.outbox_event WHERE event_type = 'DispatchSampleDone'"
    )
    args = {
        "event_id": str(event_id),
        "event_type": "DispatchSampleDone",
        "organization_id": str(org),
    }
    assert [
        (r["queue_name"], r["task_name"], json.loads(r["args"]), r["status"])
        for r in await _jobs(app_rw)
    ] == [
        ("default", "search.index_page", args, "todo"),
        ("publication", "publication.on_page_archived", args, "todo"),
    ]
    pending = await app_rw.fetchval(
        "SELECT count(*) FROM app.outbox_event WHERE dispatched_at IS NULL"
    )
    assert pending == 0
    # Nothing left: a second run distributes nothing again.
    assert (
        await OutboxDispatcher(sessions, subscriptions=_subscriptions).run()
        == dispatcher.DispatchReport()
    )
    assert len(await _jobs(app_rw)) == 2


async def test_concurrent_dispatchers_distribute_each_event_once(
    sessions: async_sessionmaker[AsyncSession], org: UUID, app_rw: asyncpg.Connection
):
    await _add(sessions, org, *(DONE for _ in range(60)))
    reports = await asyncio.gather(
        *(
            OutboxDispatcher(sessions, subscriptions=_subscriptions, batch_size=7).run()
            for _ in range(4)
        )
    )
    assert sum(r.dispatched for r in reports) == 60
    deferred = await _jobs(app_rw, "search.index_page")
    assert len({json.loads(r["args"])["event_id"] for r in deferred}) == len(deferred) == 60


async def test_a_failing_event_is_counted_without_blocking_the_others(
    sessions: async_sessionmaker[AsyncSession], org: UUID, app_rw: asyncpg.Connection
):
    await _add(sessions, org, DispatchSampleBroken(sample_id=AGGREGATE), DONE)
    run = OutboxDispatcher(sessions, subscriptions=_subscriptions, max_attempts=2)
    assert (await run.run()).failed == 1
    rows = await app_rw.fetch(
        "SELECT event_type, dispatched_at IS NOT NULL AS dispatched, attempts, last_error"
        " FROM app.outbox_event ORDER BY event_type"
    )
    assert [tuple(r) for r in rows] == [
        ("DispatchSampleBroken", False, 1, "LookupError"),
        ("DispatchSampleDone", True, 0, None),
    ]
    assert len(await _jobs(app_rw)) == 2  # the broken event's savepoint left no job
    await run.run()
    assert await run.run() == dispatcher.DispatchReport()  # given up after 2 attempts
    assert (
        await app_rw.fetchval("SELECT attempts FROM app.outbox_event WHERE dispatched_at IS NULL")
        == 2
    )


async def test_purges_remove_only_what_is_old_enough(
    sessions: async_sessionmaker[AsyncSession], org: UUID, app_rw: asyncpg.Connection
):
    await _add(sessions, org, DONE, DONE, DONE)
    old, recent, pending = await app_rw.fetchval(
        "SELECT array_agg(id ORDER BY id) FROM app.outbox_event"
    )
    await app_rw.execute(
        "UPDATE app.outbox_event SET dispatched_at = now() - interval '91 days' WHERE id = $1", old
    )
    await app_rw.execute(
        "UPDATE app.outbox_event SET dispatched_at = now() - interval '89 days' WHERE id = $1",
        recent,
    )
    await app_rw.execute(
        "INSERT INTO app.processed_event (event_id, handler_name, processed_at) VALUES"
        " ($1, 'search.index_page', now() - interval '91 days'),"
        " ($2, 'search.index_page', now() - interval '89 days')",
        old,
        recent,
    )
    purger = OutboxPurger(sessions, batch=1)  # several batches
    assert await purger.purge_outbox() == 1
    assert await purger.purge_processed_events() == 1
    kept = await app_rw.fetchval("SELECT array_agg(id ORDER BY id) FROM app.outbox_event")
    assert kept == [recent, pending]
    marks = await app_rw.fetchval("SELECT array_agg(event_id) FROM app.processed_event")
    assert marks == [recent]


# --- through Procrastinate --------------------------------------------------------------------


@pytest.fixture
async def worker_app(
    kimoko_postgres_at_head: KimokoPostgres, sessions: async_sessionmaker[AsyncSession]
) -> AsyncIterator[tuple[procrastinate.App, list[dict[str, object]]]]:
    pg = kimoko_postgres_at_head
    received: list[dict[str, object]] = []
    handlers = procrastinate.Blueprint()

    @handlers.task(name="tests.record_event", queue="default")
    async def record_event(**args: object) -> None:
        received.append(args)

    subscribe(DispatchSampleDone, handler="tests.record_event", queue="default")
    app = procrastinate.App(
        connector=jobs.connector(
            pg.dsn("app_rw", "kimoko_private"),
            SecretStr(pg.passwords["app_rw"]),
            application_name="kimoko-test-worker",
        )
    )
    app.add_tasks_from(dispatcher.blueprint, namespace="")
    app.add_tasks_from(handlers, namespace="")
    try:
        async with app.open_async():
            yield app, received
    finally:
        unsubscribe_all(DispatchSampleDone)


async def _work(
    app: procrastinate.App, sessions: async_sessionmaker[AsyncSession], queue: str
) -> None:
    await app.run_worker_async(
        queues=[queue],
        wait=False,
        delete_jobs="successful",
        install_signal_handlers=False,
        additional_context=jobs.additional_context(jobs.JobResources(sessions)),
    )


async def test_an_event_reaches_its_handler_through_the_workers(
    worker_app: tuple[procrastinate.App, list[dict[str, object]]],
    sessions: async_sessionmaker[AsyncSession],
    org: UUID,
    app_rw: asyncpg.Connection,
):
    app, received = worker_app
    await _add(sessions, org, DONE)
    listener = OutboxListener(app)
    await listener.wake()
    await listener.wake()  # queueing lock: still one waiting run
    assert len(await _jobs(app_rw, "core.dispatch_outbox")) == 1
    await _work(app, sessions, "outbox")
    assert (
        await app_rw.fetchval("SELECT count(*) FROM app.outbox_event WHERE dispatched_at IS NULL")
        == 0
    )
    await _work(app, sessions, "default")
    event_id = await app_rw.fetchval("SELECT id FROM app.outbox_event")
    assert received == [
        {"event_id": str(event_id), "event_type": "DispatchSampleDone", "organization_id": str(org)}
    ]
    # Successful jobs are deleted; only a periodic safety-net run may be waiting.
    assert await _jobs(app_rw, "tests.record_event") == []
    leftovers = await _jobs(app_rw, "core.dispatch_outbox")
    assert all(json.loads(r["args"]).keys() == {"timestamp"} for r in leftovers)


async def test_a_committed_event_wakes_the_dispatcher(
    worker_app: tuple[procrastinate.App, list[dict[str, object]]],
    sessions: async_sessionmaker[AsyncSession],
    org: UUID,
    app_rw: asyncpg.Connection,
):
    app, _ = worker_app
    listening = asyncio.create_task(OutboxListener(app).listen())
    try:
        for _ in range(50):  # the start-up wake-up, then LISTEN is in place
            if await _jobs(app_rw, "core.dispatch_outbox"):
                break
            await asyncio.sleep(0.1)
        woken = False
        for _ in range(10):
            await app_rw.execute("DELETE FROM procrastinate.procrastinate_jobs")
            await _add(sessions, org, DONE)
            for _ in range(20):
                if await _jobs(app_rw, "core.dispatch_outbox"):
                    woken = True
                    break
                await asyncio.sleep(0.1)
            if woken:
                break
        assert woken
    finally:
        listening.cancel()
        with pytest.raises(asyncio.CancelledError):
            await listening
