"""Idempotent handlers on the real database, role `app_rw` (E2.4; ARCH-04, ARCHITECTURE.md §9.2).

An event is handled once from the business point of view (ROADMAP E2 ⛔): a replayed job, two
concurrent jobs, a failure, or a worker killed during the transaction or after its commit
leave exactly one effect and one `processed_event` mark.
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from datetime import timedelta
from uuid import UUID

import asyncpg
import procrastinate
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import jobs
from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.dispatcher import OutboxDispatcher, StalledJobs
from kimoko.core.events import Outbox, subscribe, unsubscribe_all
from kimoko.core.handlers import HandlerJobError, ReceivedEvent, run_handler
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.core import killable_worker
from tests.integration.core.killable_worker import HANDLER, EffectRequested, apply_effect

pytestmark = pytest.mark.docker

ORG = UUID("0193a1b2-0000-7000-8000-000000000e41")
OTHER_ORG = UUID("0193a1b2-0000-7000-8000-000000000e42")
SAMPLE = UUID("0193a1b2-0000-7000-8000-000000000e43")
SYSTEM = AuditActor.system_actor("system:test")
BACKEND = pathlib.Path(__file__).resolve().parents[3]
outbox = Outbox()


@pytest.fixture
async def effects(
    kimoko_postgres_at_head: KimokoPostgres, sessions: object
) -> AsyncIterator[asyncpg.Connection]:
    """Two organisations and a throwaway effect table; yields an `app_rw` connection."""
    pg = kimoko_postgres_at_head
    owner = await owner_connection(pg)
    try:
        await owner.execute(
            "INSERT INTO app.organization (id, slug, name, hosting_country) VALUES"
            " ($1, 'handlers-a', 'Organisation A', 'CG'),"
            " ($2, 'handlers-b', 'Organisation B', 'CG')",
            ORG,
            OTHER_ORG,
        )
        await owner.execute(
            "CREATE TABLE app.handler_effect (event_id uuid NOT NULL, sample_id uuid NOT NULL);"
            " GRANT SELECT, INSERT ON app.handler_effect TO app_rw"
        )
        conn = await asyncpg.connect(pg.dsn("app_rw", "kimoko_private"))
        try:
            yield conn
        finally:
            await conn.close()
    finally:
        await owner.execute("DROP TABLE IF EXISTS app.handler_effect")
        await owner.close()


@pytest.fixture
def subscribed() -> Iterator[None]:
    subscribe(EffectRequested, handler=HANDLER, queue="default")
    try:
        yield
    finally:
        unsubscribe_all(EffectRequested)


async def _emit(sessions: async_sessionmaker[AsyncSession], org: UUID | None = ORG) -> UUID:
    scope = DbScope.for_platform() if org is None else DbScope.for_organization(org)
    async with UnitOfWork(sessions, scope) as uow:
        return await outbox.add(uow, SYSTEM, EffectRequested(sample_id=SAMPLE))


async def _handle(
    sessions: async_sessionmaker[AsyncSession],
    event_id: UUID,
    org: UUID | None = ORG,
    body: object = apply_effect,
    event_type: str = "EffectRequested",
) -> bool:
    return await run_handler(
        sessions,
        handler=HANDLER,
        event=EffectRequested,
        body=body,  # type: ignore[arg-type]
        event_id=str(event_id),
        event_type=event_type,
        organization_id=None if org is None else str(org),
    )


async def _counts(conn: asyncpg.Connection) -> tuple[int, int]:
    applied = await conn.fetchval("SELECT count(*) FROM app.handler_effect")
    marked = await conn.fetchval("SELECT count(*) FROM app.processed_event")
    return applied, marked


async def test_a_replayed_event_has_one_effect(
    sessions: async_sessionmaker[AsyncSession], effects: asyncpg.Connection
):
    event_id = await _emit(sessions)
    assert await _handle(sessions, event_id) is True
    assert await _handle(sessions, event_id) is False
    assert await _counts(effects) == (1, 1)
    mark = await effects.fetchrow("SELECT event_id, handler_name FROM app.processed_event")
    assert tuple(mark) == (event_id, HANDLER)


async def test_concurrent_jobs_for_one_event_apply_it_once(
    sessions: async_sessionmaker[AsyncSession], effects: asyncpg.Connection
):
    event_id = await _emit(sessions)
    results = await asyncio.gather(*(_handle(sessions, event_id) for _ in range(5)))
    assert sorted(results) == [False, False, False, False, True]
    assert await _counts(effects) == (1, 1)


async def test_a_failed_handler_leaves_neither_effect_nor_mark(
    sessions: async_sessionmaker[AsyncSession], effects: asyncpg.Connection
):
    event_id = await _emit(sessions)

    async def fails_after_effect(uow: UnitOfWork, received: ReceivedEvent[EffectRequested]) -> None:
        await apply_effect(uow, received)
        raise ConnectionResetError("lost")

    with pytest.raises(ConnectionResetError):
        await _handle(sessions, event_id, body=fails_after_effect)
    assert await _counts(effects) == (0, 0)
    assert await _handle(sessions, event_id) is True  # the retry applies it
    assert await _counts(effects) == (1, 1)


async def test_the_handler_receives_the_event_read_back_from_the_outbox(
    sessions: async_sessionmaker[AsyncSession], effects: asyncpg.Connection
):
    seen: list[tuple[ReceivedEvent[EffectRequested], DbScope]] = []

    async def record(uow: UnitOfWork, received: ReceivedEvent[EffectRequested]) -> None:
        seen.append((received, uow.scope))

    event_id = await _emit(sessions)
    platform_event = await _emit(sessions, org=None)
    await _handle(sessions, event_id, body=record)
    await _handle(sessions, platform_event, org=None, body=record)
    (received, scope), (platform_received, platform_scope) = seen
    assert received.event == EffectRequested(sample_id=SAMPLE)
    assert (received.event_id, received.organization_id) == (event_id, ORG)
    assert received.actor == SYSTEM
    assert scope == DbScope.for_organization(ORG)
    assert (platform_received.organization_id, platform_scope) == (None, DbScope.for_platform())


@pytest.mark.parametrize(
    ("org", "event_type", "message"),
    [
        (OTHER_ORG, "EffectRequested", "job arguments differ"),
        (None, "EffectRequested", "job arguments differ"),
        (ORG, "SomethingElse", "handles EffectRequested"),
    ],
)
async def test_a_job_that_does_not_match_its_event_fails_without_mark(
    sessions: async_sessionmaker[AsyncSession],
    effects: asyncpg.Connection,
    org: UUID | None,
    event_type: str,
    message: str,
):
    event_id = await _emit(sessions)
    with pytest.raises(HandlerJobError, match=message):
        await _handle(sessions, event_id, org=org, event_type=event_type)
    assert await _counts(effects) == (0, 0)


async def test_an_event_missing_from_the_outbox_fails(
    sessions: async_sessionmaker[AsyncSession], effects: asyncpg.Connection
):
    with pytest.raises(HandlerJobError, match="not in the outbox"):
        await _handle(sessions, UUID("0193a1b2-0000-7000-8000-000000000e4f"))
    assert await _counts(effects) == (0, 0)


# --- a real worker, killed ---------------------------------------------------------------------


@pytest.fixture
async def worker_app(
    kimoko_postgres_at_head: KimokoPostgres, subscribed: None
) -> AsyncIterator[procrastinate.App]:
    pg = kimoko_postgres_at_head
    app = procrastinate.App(
        connector=jobs.connector(
            pg.dsn("app_rw", "kimoko_private"),
            SecretStr(pg.passwords["app_rw"]),
            application_name="kimoko-test-worker",
        )
    )
    app.add_tasks_from(killable_worker.blueprint, namespace="")
    async with app.open_async():
        yield app


def _start_worker(pg: KimokoPostgres, stage: str, flag: pathlib.Path) -> subprocess.Popen[bytes]:
    env = os.environ | {
        "KIMOKO_TEST_DSN": pg.dsn("app_rw", "kimoko_private"),
        "KIMOKO_TEST_PASSWORD": pg.passwords["app_rw"],
    }
    # Plain subprocess: asyncio subprocesses need the Proactor loop on Windows.
    return subprocess.Popen(
        [sys.executable, "-m", "tests.integration.core.killable_worker", str(flag), stage],
        cwd=BACKEND,
        env=env,
    )


async def _kill_worker_at(pg: KimokoPostgres, stage: str, flag: pathlib.Path) -> None:
    """Start the killable worker, wait until it holds the job at `stage`, kill it."""
    process = await asyncio.to_thread(_start_worker, pg, stage, flag)
    try:
        for _ in range(600):
            if await asyncio.to_thread(flag.exists) or process.poll() is not None:
                break
            await asyncio.sleep(0.1)
        reached = await asyncio.to_thread(flag.exists)
        assert reached, f"worker never reached {stage} (exit {process.poll()})"
    finally:
        process.kill()  # no clean shutdown: SIGKILL / TerminateProcess
        await asyncio.to_thread(process.wait, 30)


@pytest.mark.parametrize("stage", ["in_transaction", "after_commit"])
async def test_a_worker_killed_while_handling_applies_the_event_once(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    effects: asyncpg.Connection,
    worker_app: procrastinate.App,
    tmp_path: pathlib.Path,
    stage: str,
):
    event_id = await _emit(sessions)
    assert (await OutboxDispatcher(sessions).run()).jobs == 1
    await _kill_worker_at(kimoko_postgres_at_head, stage, tmp_path / "holding")

    job = await effects.fetchrow(
        "SELECT status::text AS status, args FROM procrastinate.procrastinate_jobs"
        " WHERE task_name = $1",
        HANDLER,
    )
    assert job["status"] == "doing"  # left behind by the dead worker
    assert json.loads(job["args"])["event_id"] == str(event_id)
    # Killed during the transaction: PostgreSQL rolled it back. After commit: effect and mark.
    expected = (0, 0) if stage == "in_transaction" else (1, 1)
    for _ in range(100):  # the server notices the dropped connection
        if await _counts(effects) == expected:
            break
        await asyncio.sleep(0.1)
    assert await _counts(effects) == expected

    # The worker restarts: the stalled job goes back to `todo` and runs again.
    assert await StalledJobs(worker_app, after=timedelta(0)).retry() == 1
    await worker_app.run_worker_async(
        queues=["default"],
        wait=False,
        delete_jobs="successful",
        install_signal_handlers=False,
        additional_context=jobs.additional_context(jobs.JobResources(sessions)),
    )
    assert await _counts(effects) == (1, 1)
    remaining = await effects.fetchval(
        "SELECT count(*) FROM procrastinate.procrastinate_jobs WHERE task_name = $1", HANDLER
    )
    assert remaining == 0


async def test_a_live_worker_s_job_is_not_retried(
    sessions: async_sessionmaker[AsyncSession],
    effects: asyncpg.Connection,
    worker_app: procrastinate.App,
):
    await _emit(sessions)
    await OutboxDispatcher(sessions).run()
    worker_id = await worker_app.job_manager.register_worker()  # heartbeat: now
    await effects.execute(
        "UPDATE procrastinate.procrastinate_jobs SET status = 'doing', worker_id = $1"
        " WHERE task_name = $2",
        worker_id,
        HANDLER,
    )
    assert await StalledJobs(worker_app).retry() == 0
