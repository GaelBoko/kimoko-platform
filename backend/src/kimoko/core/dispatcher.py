"""Outbox dispatcher and purges (ARCHITECTURE.md §9.2, §10.3; DATABASE_DESIGN.md §13.2, §13.6).

`core.dispatch_outbox` (queue `outbox`) takes a batch of pending events with
`FOR UPDATE SKIP LOCKED`, defers one Procrastinate job per subscription (`core.events.subscribe`)
and sets `dispatched_at`, in one transaction: Procrastinate lives in the same database, so an
event is never lost nor distributed twice. Each event runs in its own savepoint: a failure
increments `attempts` and records the error type in `last_error` (never content) without
blocking the others; after `MAX_ATTEMPTS` the event stays pending and visible to supervision.

Wake-ups: `OutboxListener` (`LISTEN outbox`, notified by `trg_outbox_notify` at COMMIT) defers the
task, and a periodic run every 2 seconds is the safety net. A queueing lock keeps at most one
waiting run, a lock at most one running.

Purges (DB-21, §13.6): dispatched events and processed-event marks older than 90 days, daily,
by batches. The jobs a handler receives carry `event_id`, `event_type` and `organization_id`.

Stalled jobs (E2.4): a worker killed while running a job leaves it `doing` for ever.
`core.retry_stalled_jobs` puts back to `todo` the jobs of workers silent for `STALLED_AFTER`
(Procrastinate heartbeats every 10 s); every task is idempotent (§10.2), and handlers skip an
event already handled (`core.handlers`).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

import procrastinate
import structlog
from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy import CursorResult, TextClause, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.events import Subscription, subscriptions_for
from kimoko.core.jobs import resources

DISPATCH_TASK: Final = "core.dispatch_outbox"
OUTBOX_CHANNEL: Final = "outbox"
BATCH_SIZE: Final = 100
MAX_ATTEMPTS: Final = 10
OUTBOX_RETENTION: Final = timedelta(days=90)  # DB-21
PROCESSED_EVENT_RETENTION: Final = timedelta(days=90)  # DATABASE_DESIGN.md §13.6
PURGE_BATCH: Final = 5000
LISTEN_RETRY_SECONDS: Final = 5.0
# Procrastinate's worker default (`stalled_worker_timeout`): three missed heartbeats.
STALLED_AFTER: Final = timedelta(seconds=30)

_log = structlog.get_logger(__name__)

_PENDING = text(
    "SELECT id, organization_id, event_type FROM app.outbox_event"
    " WHERE dispatched_at IS NULL AND attempts < :max_attempts"
    " ORDER BY occurred_at, id LIMIT :limit FOR UPDATE SKIP LOCKED"
)
# Procrastinate's own defer function, so that its triggers wake the workers of each queue.
_DEFER = text(
    "SELECT procrastinate.procrastinate_defer_jobs_v2(ARRAY("
    "SELECT ROW(job->>'queue', job->>'task', 0, NULL, NULL, job->'args', NULL, NULL)"
    "::procrastinate.procrastinate_job_to_defer_v2"
    " FROM jsonb_array_elements(CAST(:jobs AS jsonb)) AS job))"
)
_DISPATCHED = text("UPDATE app.outbox_event SET dispatched_at = :now WHERE id = :id")
_FAILED = text(
    "UPDATE app.outbox_event SET attempts = attempts + 1, last_error = :error WHERE id = :id"
)
_PURGE_OUTBOX = text(
    "DELETE FROM app.outbox_event WHERE id IN (SELECT id FROM app.outbox_event"
    " WHERE dispatched_at < :cutoff ORDER BY dispatched_at LIMIT :limit)"
)
_PURGE_PROCESSED = text(
    "DELETE FROM app.processed_event WHERE (event_id, handler_name) IN ("
    "SELECT event_id, handler_name FROM app.processed_event"
    " WHERE processed_at < :cutoff ORDER BY processed_at LIMIT :limit)"
)


@dataclass(frozen=True, slots=True)
class DispatchReport:
    dispatched: int = 0
    jobs: int = 0
    failed: int = 0

    def __add__(self, other: DispatchReport) -> DispatchReport:
        return DispatchReport(
            self.dispatched + other.dispatched, self.jobs + other.jobs, self.failed + other.failed
        )


class OutboxDispatcher:
    """Distributes pending events to their subscribers (every organisation, no RLS: DB-03)."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        *,
        subscriptions: Callable[[str], tuple[Subscription, ...]] = subscriptions_for,
        batch_size: int = BATCH_SIZE,
        max_attempts: int = MAX_ATTEMPTS,
    ) -> None:
        self._sessions = sessions
        self._subscriptions = subscriptions
        self._batch_size = batch_size
        self._max_attempts = max_attempts

    async def run(self) -> DispatchReport:
        """Dispatch until no event is pending; stop at the first failure (retried next run)."""
        total = DispatchReport()
        while True:
            report, seen = await self._batch()
            total += report
            if seen < self._batch_size or report.failed:
                return total

    async def _batch(self) -> tuple[DispatchReport, int]:
        report = DispatchReport()
        async with UnitOfWork(self._sessions, DbScope.for_platform()) as uow:
            rows = (
                await uow.session.execute(
                    _PENDING, {"max_attempts": self._max_attempts, "limit": self._batch_size}
                )
            ).all()
            for row in rows:
                try:
                    async with uow.session.begin_nested():
                        jobs = await self._defer(
                            uow.session, row.id, row.event_type, row.organization_id
                        )
                        await uow.session.execute(_DISPATCHED, {"id": row.id, "now": clock.now()})
                except Exception as exc:  # one event never blocks the batch
                    error = type(exc).__name__[:200]
                    await uow.session.execute(_FAILED, {"id": row.id, "error": error})
                    _log.warning("outbox_dispatch_failed", event_id=str(row.id), error=error)
                    report += DispatchReport(failed=1)
                else:
                    report += DispatchReport(dispatched=1, jobs=jobs)
        return report, len(rows)

    async def _defer(
        self, session: AsyncSession, event_id: object, event_type: str, organization_id: object
    ) -> int:
        subscriptions = self._subscriptions(event_type)
        if not subscriptions:
            return 0
        args = {
            "event_id": str(event_id),
            "event_type": event_type,
            "organization_id": None if organization_id is None else str(organization_id),
        }
        jobs = [{"queue": s.queue, "task": s.handler, "args": args} for s in subscriptions]
        await session.execute(_DEFER, {"jobs": json.dumps(jobs)})
        return len(jobs)


class OutboxPurger:
    """Deletes what DATABASE_DESIGN.md §13.6 allows, by batches (one transaction each)."""

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], *, batch: int = PURGE_BATCH
    ) -> None:
        self._sessions = sessions
        self._batch = batch

    async def purge_outbox(self) -> int:
        return await self._purge(_PURGE_OUTBOX, clock.now() - OUTBOX_RETENTION)

    async def purge_processed_events(self) -> int:
        return await self._purge(_PURGE_PROCESSED, clock.now() - PROCESSED_EVENT_RETENTION)

    async def _purge(self, statement: TextClause, cutoff: datetime) -> int:
        total = 0
        while True:
            async with UnitOfWork(self._sessions, DbScope.for_platform()) as uow:
                result = await uow.session.execute(
                    statement, {"cutoff": cutoff, "limit": self._batch}
                )
                assert isinstance(result, CursorResult)  # a DELETE
                deleted = result.rowcount
            total += deleted
            if deleted < self._batch:
                return total


class StalledJobs:
    """Puts back to `todo` the jobs left `doing` by dead workers (every queue)."""

    def __init__(self, app: procrastinate.App, *, after: timedelta = STALLED_AFTER) -> None:
        self._app = app
        self._after = after

    async def retry(self) -> int:
        manager = self._app.job_manager
        stalled = list(
            await manager.get_stalled_jobs(seconds_since_heartbeat=self._after.total_seconds())
        )
        for job in stalled:
            _log.warning("job_stalled_retried", job_id=job.id, task=job.task_name)
            await manager.retry_job(job)
        return len(stalled)


class OutboxListener:
    """Defers `core.dispatch_outbox` on each `NOTIFY outbox` (worker serving `outbox`)."""

    def __init__(self, app: procrastinate.App) -> None:
        self._app = app

    async def wake(self) -> None:
        # AlreadyEnqueued: a run is already waiting, it will see this event.
        with contextlib.suppress(AlreadyEnqueued):
            await self._app.configure_task(DISPATCH_TASK, allow_unknown=False).defer_async()

    async def _on_notification(self, *, channel: str, payload: str) -> None:
        await self.wake()

    async def listen(self) -> None:
        """Runs until cancelled; the periodic run covers the time it is down."""
        while True:
            try:
                await self.wake()  # events committed while no dispatcher was listening
                await self._app.connector.listen_notify(self._on_notification, [OUTBOX_CHANNEL])
            except Exception as exc:
                _log.warning("outbox_listener_failed", error=type(exc).__name__)
                await asyncio.sleep(LISTEN_RETRY_SECONDS)


blueprint = procrastinate.Blueprint()


@blueprint.periodic(cron="* * * * * */2")
@blueprint.task(
    name=DISPATCH_TASK,
    queue="outbox",
    pass_context=True,
    lock=DISPATCH_TASK,
    queueing_lock=DISPATCH_TASK,
)
async def dispatch_outbox(context: procrastinate.JobContext, timestamp: int | None = None) -> None:
    report = await OutboxDispatcher(resources(context).sessions).run()
    if report.dispatched or report.failed:
        _log.info(
            "outbox_dispatched",
            dispatched=report.dispatched,
            jobs=report.jobs,
            failed=report.failed,
        )


@blueprint.periodic(cron="30 1 * * *")
@blueprint.task(name="core.purge_outbox", queue="default", pass_context=True)
async def purge_outbox(context: procrastinate.JobContext, timestamp: int) -> None:
    deleted = await OutboxPurger(resources(context).sessions).purge_outbox()
    _log.info("outbox_purged", deleted=deleted)


@blueprint.periodic(cron="45 1 * * *")
@blueprint.task(name="core.purge_processed_events", queue="default", pass_context=True)
async def purge_processed_events(context: procrastinate.JobContext, timestamp: int) -> None:
    deleted = await OutboxPurger(resources(context).sessions).purge_processed_events()
    _log.info("processed_events_purged", deleted=deleted)


@blueprint.periodic(cron="* * * * *")
@blueprint.task(
    name="core.retry_stalled_jobs",
    queue="default",
    pass_context=True,
    lock="core.retry_stalled_jobs",
    queueing_lock="core.retry_stalled_jobs",
)
async def retry_stalled_jobs(context: procrastinate.JobContext, timestamp: int) -> None:
    await StalledJobs(context.app).retry()
