"""`kimoko` commands and the two FastAPI applications, without any database (E0.7)."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from typer.testing import CliRunner

from kimoko import cli, main_api, main_public_api, worker
from kimoko.core.config import ConfigurationError, PublisherSettings, WorkerSettings

runner = CliRunner()


@pytest.fixture(autouse=True)
def _no_global_logging(monkeypatch):
    # The commands configure the root logger on the runner's temporary stdout; keep the
    # process-wide configuration of the other tests untouched.
    monkeypatch.setattr(cli, "configure_logging", lambda *a, **k: None)
    monkeypatch.setattr(cli, "configure_tracing", lambda *a, **k: None)


# --- seed-dev (DEP-19) ---------------------------------------------------------------------


@pytest.mark.parametrize("environment", ["test", "staging", "prod"])
def test_seed_dev_refused_outside_dev(monkeypatch, environment):
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", environment)
    result = runner.invoke(cli.app, ["seed-dev"])
    assert result.exit_code == 1


def test_seed_dev_refused_without_environment(monkeypatch):
    monkeypatch.delenv("KIMOKO_ENVIRONMENT", raising=False)
    result = runner.invoke(cli.app, ["seed-dev"])
    assert result.exit_code == cli.CONFIGURATION_EXIT_CODE


def test_seed_dev_runs_in_dev(monkeypatch):
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", "dev")
    seeded: list[tuple[str, str, str]] = []
    monkeypatch.setattr(cli, "_bootstrap_canary", lambda *a: seeded.append(a))
    result = runner.invoke(cli.app, ["seed-dev"])
    assert result.exit_code == 0
    assert seeded == [("seed-dev", "canari", "Organisation canari")]  # E11.8


def test_seed_dev_needs_the_canary_configuration(monkeypatch):
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", "dev")
    result = runner.invoke(cli.app, ["seed-dev"])
    assert result.exit_code == cli.CONFIGURATION_EXIT_CODE


# --- bootstrap-canary (E11.8, SEC-19) ------------------------------------------------------


@pytest.mark.parametrize("environment", ["test", "prod"])
def test_bootstrap_canary_refused_in_test_and_prod(monkeypatch, environment):
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", environment)
    seeded: list[object] = []
    monkeypatch.setattr(cli, "_bootstrap_canary", lambda *a: seeded.append(a))
    result = runner.invoke(cli.app, ["bootstrap-canary"])
    assert result.exit_code == 1
    assert seeded == []


@pytest.mark.parametrize("environment", ["dev", "staging"])
def test_bootstrap_canary_runs_in_dev_and_staging(monkeypatch, environment):
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", environment)
    seeded: list[tuple[str, str, str]] = []
    monkeypatch.setattr(cli, "_bootstrap_canary", lambda *a: seeded.append(a))
    result = runner.invoke(
        cli.app, ["bootstrap-canary", "--slug", "canari-b", "--name", " Canari B "]
    )
    assert result.exit_code == 0, result.output
    assert seeded == [("bootstrap-canary", "canari-b", "Canari B")]


@pytest.mark.parametrize("arguments", [["--slug", "Canari"], ["--name", "  "]])
def test_bootstrap_canary_refuses_invalid_arguments(monkeypatch, arguments):
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", "dev")
    result = runner.invoke(cli.app, ["bootstrap-canary", *arguments])
    assert result.exit_code == 2


def test_bootstrap_canary_refuses_missing_configuration(monkeypatch):
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", "staging")
    result = runner.invoke(cli.app, ["bootstrap-canary"])
    assert result.exit_code == cli.CONFIGURATION_EXIT_CODE


# --- process commands refuse an incomplete configuration --------------------------------


@pytest.mark.parametrize("command", ["api", "public-api", "migrate"])
def test_process_refuses_missing_configuration(monkeypatch, command):
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", "test")
    served = []
    monkeypatch.setattr(cli, "_serve", lambda *a: served.append(a))
    result = runner.invoke(cli.app, [command])
    assert result.exit_code == cli.CONFIGURATION_EXIT_CODE
    assert served == []


def test_publisher_rebuild_refuses_missing_configuration(monkeypatch):
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", "test")
    result = runner.invoke(cli.app, ["publisher", "rebuild", "--org", "plateforme"])
    assert result.exit_code == cli.CONFIGURATION_EXIT_CODE


def test_publisher_rebuild_requires_an_organisation():
    result = runner.invoke(cli.app, ["publisher", "rebuild"])
    assert result.exit_code != 0
    assert "publisher" in runner.invoke(cli.app, ["--help"]).output


def test_cli_lists_every_command():
    result = runner.invoke(cli.app, ["--help"])
    commands = (
        "api",
        "public-api",
        "worker",
        "migrate",
        "seed-dev",
        "bootstrap-canary",
        "healthcheck",
    )
    for command in (*commands, "worker-healthcheck"):
        assert command in result.output


# --- healthcheck ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url", ["https://127.0.0.1:8000/api/v1/ready", "http://example.org/api/v1/ready", "file:///etc"]
)
def test_healthcheck_probes_local_http_only(url):
    result = runner.invoke(cli.app, ["healthcheck", "--url", url])
    assert result.exit_code == 2


def test_healthcheck_fails_when_nothing_listens():
    result = runner.invoke(
        cli.app, ["healthcheck", "--url", "http://127.0.0.1:9/api/v1/ready", "--timeout", "0.5"]
    )
    assert result.exit_code == 1


# --- worker queues -------------------------------------------------------------------------


def test_queues_are_split_and_deduplicated():
    assert worker.parse_queues(["default,outbox", "fixity", "outbox"]) == (
        "default",
        "outbox",
        "fixity",
    )


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ([], "at least one queue"),
        (["default,mail"], "unknown queues: mail"),
        (["default,publication"], "publication must run alone"),
        (["ingest,fixity"], "ingest must run alone"),
    ],
)
def test_invalid_queue_sets_are_refused(raw, message):
    with pytest.raises(ConfigurationError, match=message):
        worker.parse_queues(raw)


class _FakeWorkerSettings:
    def __init__(self, present: set[str], *, orphan_sweep_enabled: bool = False):
        self.present = present
        self.orphan_sweep_enabled = orphan_sweep_enabled
        self.required: list[str] = []

    def require(self, *fields: str) -> None:
        self.required.extend(fields)
        missing = [f for f in fields if f not in self.present]
        if missing:
            raise ConfigurationError(f"missing variables for this worker: {missing}")


@pytest.mark.parametrize(
    ("queues", "service", "settings_class"),
    [
        (["publication"], "worker-publisher", PublisherSettings),
        (["ingest"], "worker-ingest", WorkerSettings),
        (["default,outbox,fixity"], "worker-default", WorkerSettings),
    ],
)
def test_each_queue_set_loads_its_container_configuration(
    monkeypatch, queues, service, settings_class
):
    loaded = []
    fake = _FakeWorkerSettings(
        {
            "smtp_host",
            "smtp_port",
            "smtp_user",
            "smtp_password_file",
            "mail_from",
            "kimoko_app_url",
            "clamav_host",
            "clamav_port",
        }
    )

    def load(cls):
        loaded.append(cls)
        return fake

    monkeypatch.setattr(worker, "load", load)
    plan = worker.plan(queues)
    assert (plan.service, loaded) == (service, [settings_class])


def test_ingest_worker_needs_antivirus(monkeypatch):
    monkeypatch.setattr(worker, "load", lambda cls: _FakeWorkerSettings(set()))
    with pytest.raises(ConfigurationError, match="missing variables"):
        worker.plan(["ingest"])


def test_queue_without_smtp_does_not_require_it(monkeypatch):
    fake = _FakeWorkerSettings(set())
    monkeypatch.setattr(worker, "load", lambda cls: fake)
    assert worker.plan(["fixity"]).service == "worker-default"
    assert fake.required == []


# --- applications --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("module", "prefix"), [(main_api, "/api/v1"), (main_public_api, "/public/v1")]
)
async def test_application_routes_and_middlewares(module, prefix):
    # Nothing listens on port 9: the database probe fails, the liveness route does not.
    engine = create_async_engine("postgresql+asyncpg://nobody@127.0.0.1:9/none")
    app = module.build_app(engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        health = await client.get(f"{prefix}/health", headers={"X-Request-Id": "req-test-0001"})
        ready = await client.get(f"{prefix}/ready")
        missing = await client.get(f"{prefix}/does-not-exist")
        schema = await client.get("/openapi.json")
    await engine.dispose()
    assert health.status_code == 200
    assert health.headers["X-Request-Id"] == "req-test-0001"
    assert ready.status_code == 503
    assert missing.status_code == 404
    assert missing.headers["content-type"] == "application/problem+json"
    assert missing.json()["code"] == "NOT_FOUND"
    assert schema.status_code == 404  # contract published in contracts/, not served


async def test_private_api_readiness_checks_the_key_set():
    from kimoko.core.security.tokens import TokenSettings, TokenVerifier

    keycloak = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    settings = TokenSettings(
        "https://auth.test/realms/kimoko", "kimoko-api", "http://kc/certs", 300, frozenset({"mfa"})
    )
    engine = create_async_engine("postgresql+asyncpg://nobody@127.0.0.1:9/none")
    app = main_api.build_app(engine, verifier=TokenVerifier(settings, keycloak), http=keycloak)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        ready = await client.get("/api/v1/ready")
    await engine.dispose()
    assert ready.status_code == 503
    assert ready.json()["checks"] == {"database": "unavailable", "jwks": "unavailable"}


def test_an_enabled_orphan_sweep_requires_the_credentials_of_its_account(monkeypatch):
    fake = _FakeWorkerSettings(set(), orphan_sweep_enabled=True)
    monkeypatch.setattr(worker, "load", lambda cls: fake)
    with pytest.raises(ConfigurationError):
        worker.plan(["fixity"])
    assert fake.required == [
        "s3_orphan_sweeper_access_key_file",
        "s3_orphan_sweeper_secret_key_file",
    ]
