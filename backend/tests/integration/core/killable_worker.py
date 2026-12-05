"""A real Procrastinate worker running one test handler, to be killed mid-job (E2.4, ARCH-04).

Imported by `test_handlers.py` (event, handler, blueprint) and run as a subprocess:

    python -m tests.integration.core.killable_worker <flag file> <stage>

The handler writes its effect in `app.handler_effect`. With `stage` = `in_transaction`, it then
touches the flag file and waits for ever before its transaction commits; with `after_commit`,
the claim and the effect commit, then it touches the flag file and waits before the job is
acknowledged. The test kills the process when the flag file appears. Database access comes
from `KIMOKO_TEST_DSN` and `KIMOKO_TEST_PASSWORD` (role `app_rw`).
"""

from __future__ import annotations

import asyncio
import os
import pathlib
import sys
from dataclasses import dataclass
from typing import ClassVar, Final
from uuid import UUID

import procrastinate
from pydantic import SecretStr
from sqlalchemy import text

from kimoko.core import handlers, jobs
from kimoko.core.db import UnitOfWork, create_engine, session_factory
from kimoko.core.events import DomainEvent
from kimoko.core.handlers import ReceivedEvent, event_handler

HANDLER: Final = "tests.apply_effect"
_HOLD: dict[str, pathlib.Path] = {}  # stage -> flag file, set in the subprocess only


@dataclass(frozen=True, kw_only=True, slots=True)
class EffectRequested(DomainEvent):
    event_type: ClassVar[str] = "EffectRequested"
    aggregate_type: ClassVar[str] = "sample"
    aggregate_field: ClassVar[str] = "sample_id"

    sample_id: UUID


blueprint = procrastinate.Blueprint()


async def _hold(stage: str) -> None:
    flag = _HOLD.get(stage)
    if flag is not None:
        flag.touch()
        await asyncio.Event().wait()  # until killed


@event_handler(blueprint, EffectRequested, name=HANDLER, queue="default")
async def apply_effect(uow: UnitOfWork, received: ReceivedEvent[EffectRequested]) -> None:
    await uow.session.execute(
        text("INSERT INTO app.handler_effect (event_id, sample_id) VALUES (:event, :sample)"),
        {"event": received.event_id, "sample": received.event.sample_id},
    )
    await _hold("in_transaction")


async def _main(flag: pathlib.Path, stage: str) -> None:
    _HOLD[stage] = flag
    if stage == "after_commit":
        applied = handlers.run_handler

        async def run_then_hold(*args: object, **kwargs: object) -> bool:
            result = await applied(*args, **kwargs)  # type: ignore[arg-type]
            await _hold("after_commit")
            return result

        handlers.run_handler = run_then_hold
    dsn, password = os.environ["KIMOKO_TEST_DSN"], SecretStr(os.environ["KIMOKO_TEST_PASSWORD"])
    engine = create_engine(dsn, password, application_name="kimoko-test-killable", pool_size=2)
    app = procrastinate.App(
        connector=jobs.connector(dsn, password, application_name="kimoko-test-killable")
    )
    app.add_tasks_from(blueprint, namespace="")
    async with app.open_async():
        await app.run_worker_async(
            queues=["default"],
            install_signal_handlers=False,
            additional_context=jobs.additional_context(jobs.JobResources(session_factory(engine))),
        )


if __name__ == "__main__":
    asyncio.run(
        _main(pathlib.Path(sys.argv[1]), sys.argv[2]),
        loop_factory=asyncio.SelectorEventLoop,  # psycopg async refuses Proactor (Windows)
    )
