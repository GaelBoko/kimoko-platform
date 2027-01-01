"""Schedule of `archiving.expire_exports`, queue of the revocation and delay before a request is
given up (E13.4b2, ADR 0093)."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from kimoko import worker
from kimoko.core import jobs
from kimoko.modules.archiving import tasks
from kimoko.modules.archiving.domain.export_limits import ExportLimits


def test_the_exports_expire_daily_on_the_worker_that_holds_the_store():
    task = tasks.expire_exports
    assert (task.name, task.queue, task.lock) == (
        "archiving.expire_exports",
        "fixity",
        "archiving.expire_exports",
    )
    [periodic] = tasks.blueprint.periodic_registry.periodic_tasks.values()
    assert (periodic.task, periodic.cron) == (task, "20 1 * * *")
    found = {name: t for b in worker.module_blueprints() for name, t in b.tasks.items()}
    assert found["archiving.on_page_withdrawn"].queue == "default"


async def test_a_worker_without_storage_refuses_the_task():
    resources = jobs.JobResources(None)  # type: ignore[arg-type]
    context = SimpleNamespace(additional_context=jobs.additional_context(resources))
    with pytest.raises(RuntimeError, match="storage"):
        await tasks.expire_exports.func(context, 0)


@pytest.mark.parametrize(
    ("value", "hours"), [(None, 24), (True, 24), (0, 24), (169, 24), ("2", 24), (2, 2), (168, 168)]
)
def test_the_delay_of_a_waiting_request(value: object, hours: int):
    limits = ExportLimits.from_settings({"export.request_timeout_hours": value})
    assert limits.request_timeout == timedelta(hours=hours)
