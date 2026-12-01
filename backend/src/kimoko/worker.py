"""Procrastinate worker (`kimoko worker --queue …`, ARCHITECTURE.md §9, DEPLOYMENT.md §5).

Queues (ARCH-05) and the container that runs them:

- `worker-default`: `default`, `outbox`, `fixity` — `WorkerSettings`, SMTP required;
- `worker-ingest`: `ingest` alone — `WorkerSettings`, ClamAV required, no outbound network;
- `worker-publisher`: `publication` alone — `PublisherSettings`, the only process holding the
  public-zone credentials (INV-3, ADR 0003).

`ingest` and `publication` are never combined with another queue: a container serving them
would otherwise receive credentials or network access it must not have.

The Procrastinate schema and the tasks arrive with the outbox (E2.3); until then the worker
only validates its configuration.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import procrastinate
from sqlalchemy import make_url

from kimoko.core.config import (
    ConfigurationError,
    PublisherSettings,
    WorkerSettings,
    load,
)

QUEUES: Final = ("default", "outbox", "fixity", "ingest", "publication")
ISOLATED_QUEUES: Final = frozenset({"ingest", "publication"})
_DEFAULT_REQUIRES: Final = (
    "smtp_host",
    "smtp_port",
    "smtp_user",
    "smtp_password_file",
    "mail_from",
)
_INGEST_REQUIRES: Final = ("clamav_host", "clamav_port")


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
    return WorkerPlan("worker-default", queues, settings)


def create_app(settings: WorkerSettings | PublisherSettings, *, service: str) -> procrastinate.App:
    """Procrastinate application on `kimoko_private` (schema `procrastinate`, role `app_rw`)."""
    url = make_url(settings.private_database_url).set(drivername="postgresql", password=None)
    connector = procrastinate.PsycopgConnector(
        conninfo=url.render_as_string(hide_password=False),
        kwargs={
            "password": settings.private_database_password_file.get_secret_value(),
            "application_name": f"kimoko-{service}",
        },
    )
    return procrastinate.App(connector=connector)


async def run(worker: WorkerPlan) -> None:
    app = create_app(worker.settings, service=worker.service)
    async with app.open_async():
        await app.run_worker_async(
            queues=list(worker.queues), concurrency=worker.settings.worker_concurrency
        )
