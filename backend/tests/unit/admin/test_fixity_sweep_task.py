"""`storage.fixity_sweep`: its switch, its schedule and the copies it checks (E13.2a, ADR 0092)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest
from pydantic import SecretStr

from kimoko.core import jobs
from kimoko.core.config import ConfigurationError, WorkerSettings
from kimoko.modules.admin import tasks
from kimoko.modules.admin.handlers import FIXITY_ALERT_ROLES, FIXITY_FAILED
from kimoko.modules.admin.tasks import fixity_sweep, fixity_sweeps
from kimoko.modules.storage.api import FixityService, replica_store


async def test_the_sweep_does_nothing_when_it_is_disabled():
    # No session factory, no credential: touching any of them would fail.
    resources = jobs.JobResources(
        None,  # type: ignore[arg-type]
        settings=SimpleNamespace(fixity_sweep_enabled=False),  # type: ignore[arg-type]
    )
    context = SimpleNamespace(additional_context=jobs.additional_context(resources))
    await fixity_sweep.func(context, 0)


def test_the_sweep_is_on_by_default_and_runs_daily_on_fixity():
    assert WorkerSettings.model_fields["fixity_sweep_enabled"].default is True
    assert fixity_sweep.queue == "fixity"
    assert fixity_sweep.name == "storage.fixity_sweep"
    assert fixity_sweep.lock == "storage.fixity_sweep"
    periodic = tasks.blueprint.periodic_registry.periodic_tasks.values()
    assert any(p.task is fixity_sweep and p.cron == "0 3 * * *" for p in periodic)


def _stub(monkeypatch: pytest.MonkeyPatch, replica: object | None) -> None:
    monkeypatch.setattr(tasks, "object_store", lambda _: object())
    monkeypatch.setattr(tasks, "key_provider", lambda _: object())
    monkeypatch.setattr(tasks, "replica_store", lambda _: replica)


def test_every_configured_copy_is_swept(monkeypatch: pytest.MonkeyPatch):
    _stub(monkeypatch, replica=None)
    settings = cast(WorkerSettings, object())
    assert [s.copy_location for s in fixity_sweeps(cast(Any, None), settings)] == ["primary"]

    _stub(monkeypatch, replica=object())
    found = fixity_sweeps(cast(Any, None), settings)
    assert [s.copy_location for s in found] == ["primary", "replica"]
    assert [s.copy_location for s in fixity_sweeps(cast(Any, None), settings, ["replica"])] == [
        "replica"
    ]


def test_a_copy_that_is_not_configured_is_a_configuration_error(monkeypatch: pytest.MonkeyPatch):
    _stub(monkeypatch, replica=None)
    with pytest.raises(ConfigurationError, match="replica"):
        fixity_sweeps(cast(Any, None), cast(WorkerSettings, object()), ["replica"])
    with pytest.raises(ConfigurationError, match="offsite"):
        fixity_sweeps(cast(Any, None), cast(WorkerSettings, object()), ["offsite"])


def _settings(**values: object) -> WorkerSettings:
    base: dict[str, object] = {
        "kimoko_storage_bucket_archive_replica": None,
        "s3_replica_endpoint": None,
        "s3_endpoint": "http://minio:9000",
        "s3_fixity_reader_access_key_file": None,
        "s3_fixity_reader_secret_key_file": None,
    }
    base.update(values)
    namespace = SimpleNamespace(**base)
    namespace.require = lambda *names: WorkerSettings.require(cast(Any, namespace), *names)
    return cast(WorkerSettings, namespace)


def test_no_replica_store_without_a_replica_bucket():
    assert replica_store(_settings()) is None


def test_the_replica_needs_the_read_only_account():
    with pytest.raises(ConfigurationError, match="S3_FIXITY_READER_ACCESS_KEY_FILE"):
        replica_store(_settings(kimoko_storage_bucket_archive_replica="archive-replica"))


def test_the_replica_is_read_with_its_own_account():
    store = replica_store(
        _settings(
            kimoko_storage_bucket_archive_replica="archive-replica",
            s3_fixity_reader_access_key_file=SecretStr("reader\n"),
            s3_fixity_reader_secret_key_file=SecretStr("factice"),
        )
    )
    assert store is not None


def test_an_unknown_copy_is_refused():
    with pytest.raises(ValueError, match="unknown copy"):
        FixityService(cast(Any, object()), cast(Any, object()), copy_location="elsewhere")


def test_the_alert_goes_to_administrators_and_archivists_by_e_mail_too():
    assert sorted(FIXITY_ALERT_ROLES) == ["archivist", "org_admin"]
    assert FIXITY_FAILED.code == "fixity_failed"
    assert FIXITY_FAILED.email
