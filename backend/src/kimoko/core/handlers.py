"""Idempotent event handlers (ARCH-02, ARCH-04; ARCHITECTURE.md §9.2, §10.2).

A module reacts to an event from its `handlers.py`, which exposes a Procrastinate `blueprint`:

    blueprint = procrastinate.Blueprint()

    @event_handler(blueprint, PageArchived, name="search.on_page_archived", queue="default")
    async def on_page_archived(uow: UnitOfWork, received: ReceivedEvent[PageArchived]) -> None:
        ...

`event_handler` subscribes the handler (`core.events.subscribe`) and declares its task. The job
receives identifiers only (`event_id`, `event_type`, `organization_id`, set by the dispatcher)
and `run_handler`:

1. opens a `UnitOfWork` in the organisation of the event, or the platform scope (DB-04);
2. claims `(event_id, handler_name)` in `processed_event` — a row already there means the
   event was handled: the job ends without effect; a concurrent run of the same job waits on
   the primary key until the first one commits or rolls back;
3. reads the event back from the outbox and checks it against the job's arguments;
4. calls the handler with the same `UnitOfWork`: its effect and the claim commit together, or
   neither does. A worker killed at any point leaves either both or nothing. An effect outside
   the database (an e-mail, E2.6b) comes last: it is at least once, not exactly once.

The handler also receives the worker's `JobResources` (`received.resources`: the mailer of
`worker-default`…).

A job left `doing` by a dead worker is put back to `todo` by `core.retry_stalled_jobs`
(`core.dispatcher`), then runs again and finds its claim when the effect was committed.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

import procrastinate
import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.events import DomainEvent, subscribe
from kimoko.core.jobs import JobResources, resources

# ARCHITECTURE.md §10.2 (bounded, exponential back-off): 5 attempts, about 1 min in all. A job
# that fails them all stays `failed` in Procrastinate, visible to supervision (E2.7, E13).
DEFAULT_RETRY: Final = procrastinate.RetryStrategy(max_attempts=5, exponential_wait=2)

_log = structlog.get_logger(__name__)

_CLAIM = text(
    "INSERT INTO app.processed_event (event_id, handler_name, processed_at)"
    " VALUES (:event_id, :handler, :now)"
    " ON CONFLICT (event_id, handler_name) DO NOTHING RETURNING event_id"
)
_READ = text(
    "SELECT organization_id, actor_id, actor_system, event_type, event_version, payload,"
    " correlation_id, occurred_at FROM app.outbox_event WHERE id = :id"
)


class HandlerJobError(RuntimeError):
    """A handler job that does not match its event: a defect, the job fails and stays visible."""


@dataclass(frozen=True, slots=True)
class ReceivedEvent[E: DomainEvent]:
    """What a handler receives: the event and its common fields, as read in the outbox."""

    event_id: UUID
    organization_id: UUID | None
    actor: AuditActor
    occurred_at: datetime
    correlation_id: str | None
    event: E
    resources: JobResources


type HandlerBody[E: DomainEvent] = Callable[[UnitOfWork, ReceivedEvent[E]], Awaitable[None]]


def event_handler[E: DomainEvent](
    blueprint: procrastinate.Blueprint,
    event: type[E],
    *,
    name: str,
    queue: str,
    retry: procrastinate.RetryStrategy = DEFAULT_RETRY,
) -> Callable[[HandlerBody[E]], HandlerBody[E]]:
    """Subscribe `name` to `event` on `queue` and declare its idempotent task in `blueprint`."""
    subscribe(event, handler=name, queue=queue)  # validates the name, the queue and the event

    def declare(body: HandlerBody[E]) -> HandlerBody[E]:
        @blueprint.task(name=name, queue=queue, pass_context=True, retry=retry)
        async def job(
            context: procrastinate.JobContext,
            *,
            event_id: str,
            event_type: str,
            organization_id: str | None,
        ) -> None:
            job_resources = resources(context)
            await run_handler(
                job_resources.sessions,
                resources=job_resources,
                handler=name,
                event=event,
                body=body,
                event_id=event_id,
                event_type=event_type,
                organization_id=organization_id,
            )

        return body

    return declare


async def run_handler[E: DomainEvent](
    sessions: async_sessionmaker[AsyncSession],
    *,
    handler: str,
    event: type[E],
    body: HandlerBody[E],
    event_id: str,
    event_type: str,
    organization_id: str | None,
    resources: JobResources | None = None,
) -> bool:
    """Run `body` once for this event: True if applied now, False if it had been already."""
    if event_type != event.event_type:
        raise HandlerJobError(f"{handler} handles {event.event_type}, not {event_type}")
    identifier = UUID(event_id)
    organization = None if organization_id is None else UUID(organization_id)
    scope = (
        DbScope.for_platform() if organization is None else DbScope.for_organization(organization)
    )
    async with UnitOfWork(sessions, scope) as uow:
        claim = {"event_id": identifier, "handler": handler, "now": clock.now()}
        if (await uow.session.execute(_CLAIM, claim)).scalar_one_or_none() is None:
            _log.info("event_already_handled", handler=handler, event_id=event_id)
            return False
        row = (await uow.session.execute(_READ, {"id": identifier})).one_or_none()
        if row is None:
            raise HandlerJobError(f"{handler}: event {event_id} is not in the outbox")
        if row.organization_id != organization or row.event_type != event_type:
            raise HandlerJobError(f"{handler}: job arguments differ from event {event_id}")
        if row.event_version != event.version:  # upcasting comes with the first version 2
            raise HandlerJobError(f"{handler}: {event_type} v{row.event_version} unsupported")
        payload = json.loads(row.payload) if isinstance(row.payload, str) else row.payload
        if not isinstance(payload, Mapping):
            raise HandlerJobError(f"{handler}: payload of {event_id} is not an object")
        actor = (
            AuditActor.system_actor(row.actor_system)
            if row.actor_id is None
            else AuditActor.user(row.actor_id)
        )
        await body(
            uow,
            ReceivedEvent(
                event_id=identifier,
                organization_id=organization,
                actor=actor,
                occurred_at=row.occurred_at,
                correlation_id=row.correlation_id,
                event=event.from_payload(payload),
                resources=resources or JobResources(sessions),
            ),
        )
    return True
