"""Procrastinate plumbing without a database (E2.3b; ARCHITECTURE.md §10, DEPLOYMENT.md §19)."""

from __future__ import annotations

import itertools
from datetime import UTC, datetime
from pathlib import Path

import croniter
import procrastinate
import pytest
from pydantic import SecretStr

from kimoko import worker
from kimoko.core import dispatcher, idempotency, jobs

MIGRATION_SQL = (
    Path(__file__).parents[3] / "migrations" / "private" / "sql" / "procrastinate-3.12.0-schema.sql"
)


def test_the_migration_schema_is_the_installed_procrastinate_one():
    # Upgrading Procrastinate needs a migration applying its own migration files first.
    installed = Path(procrastinate.__file__).parent / "sql" / "schema.sql"
    assert MIGRATION_SQL.read_bytes().replace(b"\r\n", b"\n") == installed.read_bytes().replace(
        b"\r\n", b"\n"
    )


def test_the_connector_resolves_procrastinate_names_without_the_password_in_the_url():
    connector = jobs.connector(
        "postgresql+asyncpg://app_rw@postgres:5432/kimoko_private",
        SecretStr("not-a-real-password"),
        application_name="kimoko-worker-default",
    )
    assert connector._pool_args["conninfo"] == "postgresql://app_rw@postgres:5432/kimoko_private"
    assert connector._pool_args["kwargs"] == {
        "password": "not-a-real-password",
        "application_name": "kimoko-worker-default",
        "options": "-c search_path=procrastinate",
    }


class _Context:
    def __init__(self, extra: dict[str, object]):
        self.additional_context = extra


def test_tasks_find_their_resources_only_in_a_kimoko_worker():
    resources = jobs.JobResources(sessions=object())  # type: ignore[arg-type]
    context = _Context(jobs.additional_context(resources))
    assert jobs.resources(context) is resources  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="outside a Kimoko worker"):
        jobs.resources(_Context({}))  # type: ignore[arg-type]


def test_core_tasks_run_on_their_queue_and_schedule():
    tasks = dispatcher.blueprint.tasks
    assert {name: task.queue for name, task in tasks.items()} == {
        "core.dispatch_outbox": "outbox",
        "core.purge_outbox": "default",
        "core.purge_processed_events": "default",
        "core.retry_stalled_jobs": "default",
    }
    assert all(jobs.TASK_NAME.fullmatch(name) for name in tasks)
    schedules = {
        periodic.task.name: periodic.cron
        for periodic in dispatcher.blueprint.periodic_registry.periodic_tasks.values()
    }
    assert schedules == {
        "core.dispatch_outbox": "* * * * * */2",
        "core.purge_outbox": "30 1 * * *",
        "core.purge_processed_events": "45 1 * * *",
        "core.retry_stalled_jobs": "* * * * *",
    }
    for name in ("core.dispatch_outbox", "core.retry_stalled_jobs"):
        assert (tasks[name].lock, tasks[name].queueing_lock) == (name, name)


def test_the_worker_app_registers_the_core_tasks_without_namespace(monkeypatch):
    settings = type(
        "S",
        (),
        {
            "private_database_url": "postgresql://app_rw@postgres:5432/kimoko_private",
            "private_database_password_file": SecretStr("x"),
        },
    )()
    app = worker.create_app(settings, service="worker-default")  # type: ignore[arg-type]
    assert set(dispatcher.blueprint.tasks) <= set(app.tasks)
    assert len(app.periodic_registry.periodic_tasks) >= 3
    assert "identity.cleanup_invitations" in app.tasks  # identity/tasks.py (E2.4b)
    assert "identity.cleanup_notifications" in app.tasks  # E2.6
    assert "audit.verify_chain" in app.tasks  # admin/tasks.py (E2.2b)
    assert "admin.on_audit_verification_requested" in app.tasks  # admin/handlers.py (E2.2b)
    assert "core.purge_idempotency_keys" in app.tasks  # core.idempotency (E2.5)


def test_idempotency_keys_are_purged_daily():
    [periodic] = idempotency.blueprint.periodic_registry.periodic_tasks.values()
    assert (periodic.task.name, periodic.cron, periodic.task.queue) == (
        "core.purge_idempotency_keys",
        "15 1 * * *",
        "default",
    )


def _admin_periodic(name: str):
    from kimoko.modules.admin import tasks as admin_tasks

    registry = admin_tasks.blueprint.periodic_registry.periodic_tasks
    [periodic] = [p for p in registry.values() if p.task.name == name]
    return periodic


def test_the_orphans_of_the_archive_are_swept_daily_at_four():
    periodic = _admin_periodic("storage.orphan_sweep")
    assert (periodic.cron, periodic.task.queue) == ("0 4 * * *", "fixity")
    assert periodic.task.lock == "storage.orphan_sweep"


def test_the_publications_past_their_date_expire_daily_at_00_15():
    """E12.1a, ADR 0083: `public-api` already hides them; the task deletes their copy (H-23)."""
    from kimoko.modules.publication import tasks as publication_tasks

    registry = publication_tasks.blueprint.periodic_registry.periodic_tasks
    [periodic] = [p for p in registry.values() if p.task.name == "publication.expire_due"]
    assert (periodic.cron, periodic.task.queue) == ("15 0 * * *", "publication")
    assert periodic.task.lock == "publication.expire_due"
    assert "publication.expire_due" in {
        name for blueprint in worker.module_blueprints() for name in blueprint.tasks
    }


def test_the_visitors_reports_are_collected_every_five_minutes_by_the_publisher():
    """E12.2a, ADR 0086 (DEPLOYMENT.md §19): on the queue of `worker-publisher` only."""
    from kimoko.modules.publication.publisher import handlers as publisher_handlers

    registry = publisher_handlers.blueprint.periodic_registry.periodic_tasks
    name = "publication.collect_incoming_reports"
    [periodic] = [p for p in registry.values() if p.task.name == name]
    assert (periodic.cron, periodic.task.queue, periodic.task.lock) == (
        "*/5 * * * *",
        "publication",
        name,
    )


def test_the_journal_chains_are_verified_daily_at_two():
    periodic = _admin_periodic("audit.verify_chain")
    assert (periodic.task.name, periodic.cron, periodic.task.queue) == (
        "audit.verify_chain",
        "0 2 * * *",
        "default",
    )
    assert periodic.task.lock == "audit.verify_chain"


def test_the_safety_net_runs_every_two_seconds():
    # croniter reads seconds in the 6th field: "*/2 * * * * *" would mean every second.
    [periodic] = [
        p
        for p in dispatcher.blueprint.periodic_registry.periodic_tasks.values()
        if p.task.name == "core.dispatch_outbox"
    ]
    runs = croniter.croniter(periodic.cron, datetime(2026, 12, 3, tzinfo=UTC))
    times = [runs.get_next(float) for _ in range(4)]
    assert [b - a for a, b in itertools.pairwise(times)] == [2.0, 2.0, 2.0]
