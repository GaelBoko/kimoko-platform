"""Procrastinate plumbing shared by tasks and handlers (ARCHITECTURE.md §10).

- `QUEUES` (ARCH-05) and the shape of task and handler names (`<module>.<verb>_<object>`,
  CLAUDE.md §9.2; same rule as `processed_event.handler_name`).
- `connector()`: Procrastinate on `kimoko_private`, schema `procrastinate`, role `app_rw`.
- `JobResources`: what the worker hands to the tasks (`pass_context=True`), through Procrastinate's
  `additional_context`; `resources(context)` reads it back. A task opens its own `UnitOfWork`
  from `sessions` (ARCHITECTURE.md §10.2). `worker-default` also hands its `mailer` (DEP-06) and
  the address of the private application (`app_url`, links in e-mails); other workers have none.
  `settings` carries the worker's configuration for the tasks that open the object store.
  `public_zone` is the publisher's `PublicZone` in `worker-publisher` only (E11.3b, ADR 0072):
  typed `object` because `core` may not name the publisher (`publisher-only`); the publisher's
  handlers narrow it with `isinstance`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

import procrastinate
from pydantic import SecretStr
from sqlalchemy import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.config import WorkerSettings
from kimoko.core.mail import Mailer

QUEUES: Final = ("default", "outbox", "fixity", "ingest", "publication")
TASK_NAME: Final = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
HANDLER_NAME: Final = TASK_NAME
_CONTEXT_KEY: Final = "kimoko"


@dataclass(frozen=True, slots=True)
class JobResources:
    sessions: async_sessionmaker[AsyncSession]
    mailer: Mailer | None = None
    app_url: str | None = None
    settings: WorkerSettings | None = None  # storage and key access of `worker-ingest` (E3.3c)
    public_zone: object | None = None  # `PublicZone` of `worker-publisher` (ADR 0072)


def resources(context: procrastinate.JobContext) -> JobResources:
    found = context.additional_context.get(_CONTEXT_KEY)
    if not isinstance(found, JobResources):
        raise RuntimeError("task run outside a Kimoko worker: no JobResources in its context")
    return found


def additional_context(job_resources: JobResources) -> dict[str, object]:
    return {_CONTEXT_KEY: job_resources}


def connector(
    url: str, password: SecretStr, *, application_name: str
) -> procrastinate.PsycopgConnector:
    """Psycopg connector whose sessions resolve Procrastinate's unqualified names."""
    parsed = make_url(url).set(drivername="postgresql", password=None)
    return procrastinate.PsycopgConnector(
        conninfo=parsed.render_as_string(hide_password=False),
        kwargs={
            "password": password.get_secret_value(),
            "application_name": application_name,
            "options": "-c search_path=procrastinate",
        },
    )
