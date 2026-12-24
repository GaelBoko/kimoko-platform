"""Procrastinate worker (`kimoko worker --queue …`, ARCHITECTURE.md §9, DEPLOYMENT.md §5).

Queues (ARCH-05) and the container that runs them:

- `worker-default`: `default`, `outbox`, `fixity` — `WorkerSettings`, SMTP required;
- `worker-ingest`: `ingest` alone — `WorkerSettings`, ClamAV required, no outbound network;
- `worker-publisher`: `publication` alone — `PublisherSettings`, the only process holding the
  public-zone credentials (INV-3, ADR 0003).

`ingest` and `publication` are never combined with another queue: a container serving them
would otherwise receive credentials or network access it must not have.

Every worker registers every task (the core tasks of `core.dispatcher`
and `core.idempotency`, and the `blueprint` of each
module's `handlers.py`, ARCH-02, and `tasks.py`) but only runs the jobs of its queues. The worker
serving `outbox` also listens to `NOTIFY outbox` to wake the dispatcher. Successful jobs are
deleted on completion; failed ones stay visible to supervision.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import importlib.util
import logging
import pkgutil
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Final

import procrastinate
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import kimoko.modules
from kimoko.core import db, dispatcher, heartbeat, idempotency, jobs
from kimoko.core.config import (
    ConfigurationError,
    PublisherSettings,
    WorkerSettings,
    load,
)
from kimoko.core.jobs import QUEUES
from kimoko.core.mail import SmtpMailer
from kimoko.modules.publication.publisher.zone import PublicZone, open_public_zone

__all__ = ["QUEUES", "WorkerPlan", "create_app", "job_resources", "parse_queues", "plan", "run"]
ISOLATED_QUEUES: Final = frozenset({"ingest", "publication"})
# Handlers outside `kimoko.modules.<m>.handlers`: those of the publisher live in its own package,
# which no other module may import (`publisher-only`, E11.3b, ADR 0072).
EXTRA_HANDLERS: Final = ("kimoko.modules.publication.publisher.handlers",)
_DEFAULT_REQUIRES: Final = (
    "smtp_host",
    "smtp_port",
    "smtp_user",
    "smtp_password_file",
    "mail_from",
    "kimoko_app_url",
)
_INGEST_REQUIRES: Final = ("clamav_host", "clamav_port")
_SWEEP_REQUIRES: Final = (
    "s3_orphan_sweeper_access_key_file",
    "s3_orphan_sweeper_secret_key_file",
)


@dataclass(frozen=True)
class WorkerPlan:
    """What a worker process serves, with the configuration it loaded."""

    service: str
    queues: tuple[str, ...]
    settings: WorkerSettings | PublisherSettings


def parse_queues(raw: Sequence[str]) -> tuple[str, ...]:
    """`--queue default,outbox --queue fixity` -> ("default", "outbox", "fixity")."""
    queues: list[str] = []
    for item in raw:
        for name in item.split(","):
            name = name.strip()
            if name and name not in queues:
                queues.append(name)
    if not queues:
        raise ConfigurationError("at least one queue is required")
    unknown = [name for name in queues if name not in QUEUES]
    if unknown:
        raise ConfigurationError(f"unknown queues: {', '.join(unknown)}")
    isolated = ISOLATED_QUEUES.intersection(queues)
    if isolated and len(queues) > 1:
        raise ConfigurationError(f"queue {min(isolated)} must run alone in its own worker")
    return tuple(queues)


def plan(raw_queues: Sequence[str]) -> WorkerPlan:
    """Validate the queues and load the configuration of the matching container."""
    queues = parse_queues(raw_queues)
    if queues == ("publication",):
        return WorkerPlan("worker-publisher", queues, load(PublisherSettings))
    settings = load(WorkerSettings)
    if queues == ("ingest",):
        settings.require(*_INGEST_REQUIRES)
        return WorkerPlan("worker-ingest", queues, settings)
    if "default" in queues:
        settings.require(*_DEFAULT_REQUIRES)
    if "fixity" in queues and settings.orphan_sweep_enabled:
        settings.require(*_SWEEP_REQUIRES)
    return WorkerPlan("worker-default", queues, settings)


def module_blueprints() -> Iterator[procrastinate.Blueprint]:
    """The `blueprint` of every `kimoko.modules.<m>.handlers` (ARCH-02) and `.tasks`, then of
    `EXTRA_HANDLERS`; importing a handlers module also registers its subscriptions
    (`core.events.subscribe`)."""
    modules = list(pkgutil.iter_modules(kimoko.modules.__path__))
    for module in modules:  # every event is declared before a handler looks one up by name
        if importlib.util.find_spec(f"kimoko.modules.{module.name}.events") is not None:
            importlib.import_module(f"kimoko.modules.{module.name}.events")
    names = [
        f"kimoko.modules.{module.name}.{part}"
        for module in modules
        for part in ("handlers", "tasks")
    ]
    for name in (*names, *EXTRA_HANDLERS):
        if importlib.util.find_spec(name) is None:
            continue
        found = getattr(importlib.import_module(name), "blueprint", None)
        if not isinstance(found, procrastinate.Blueprint):
            raise ConfigurationError(f"{name} must define a procrastinate Blueprint `blueprint`")
        yield found


def create_app(settings: WorkerSettings | PublisherSettings, *, service: str) -> procrastinate.App:
    """Procrastinate application on `kimoko_private` (schema `procrastinate`, role `app_rw`)."""
    app = procrastinate.App(
        connector=jobs.connector(
            settings.private_database_url,
            settings.private_database_password_file,
            application_name=f"kimoko-{service}",
        )
    )
    # Task names are already qualified (`<module>.<name>`): no Procrastinate namespace.
    for blueprint in (dispatcher.blueprint, idempotency.blueprint, *module_blueprints()):
        app.add_tasks_from(blueprint, namespace="")
    return app


def job_resources(
    worker: WorkerPlan,
    sessions: async_sessionmaker[AsyncSession],
    *,
    public_zone: PublicZone | None = None,
) -> jobs.JobResources:
    """What the tasks receive; the mailer only where `default` runs (SMTP required, DEP-06), the
    public zone only in `worker-publisher` (ADR 0072)."""
    settings = worker.settings
    if not isinstance(settings, WorkerSettings):
        return jobs.JobResources(sessions, public_zone=public_zone)
    if "default" not in worker.queues:
        return jobs.JobResources(sessions, settings=settings)
    # `plan` required them for `default`.
    assert settings.smtp_host is not None
    assert settings.smtp_port is not None
    assert settings.mail_from is not None
    assert settings.kimoko_app_url is not None
    mailer = SmtpMailer(
        host=settings.smtp_host,
        port=settings.smtp_port,
        user=settings.smtp_user,
        password=settings.smtp_password_file,
        sender=settings.mail_from,
    )
    return jobs.JobResources(
        sessions, mailer=mailer, app_url=str(settings.kimoko_app_url), settings=settings
    )


async def run(worker: WorkerPlan) -> None:
    settings = worker.settings
    # Procrastinate logs three INFO lines per job, i.e. per dispatcher run (every 2 s):
    # keep its warnings and errors only.
    logging.getLogger("procrastinate").setLevel(logging.WARNING)
    engine = db.create_engine(
        settings.private_database_url,
        settings.private_database_password_file,
        application_name=f"kimoko-{worker.service}",
        pool_size=settings.worker_concurrency + 1,
    )
    app = create_app(settings, service=worker.service)
    listener: asyncio.Task[None] | None = None
    zone: PublicZone | None = None
    try:
        if isinstance(settings, PublisherSettings):
            # ARCHITECTURE.md §3.3: stop at start-up rather than take jobs it could not finish.
            zone = open_public_zone(settings, pool_size=settings.worker_concurrency + 1)
            await zone.check()
        async with app.open_async(), heartbeat.beating():  # DEP-04
            if "outbox" in worker.queues:
                listener = asyncio.create_task(dispatcher.OutboxListener(app).listen())
            await app.run_worker_async(
                queues=list(worker.queues),
                concurrency=settings.worker_concurrency,
                delete_jobs="successful",
                additional_context=jobs.additional_context(
                    job_resources(worker, db.session_factory(engine), public_zone=zone)
                ),
            )
    finally:
        if listener is not None:
            listener.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await listener
        if zone is not None:
            await zone.close()
        await engine.dispose()
