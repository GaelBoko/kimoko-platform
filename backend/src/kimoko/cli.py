"""`kimoko` command line (CLAUDE.md §8.2, DEPLOYMENT.md §4: `ENTRYPOINT ["kimoko"]`).

Every process command loads its own configuration class (least privilege, `core.config`),
configures JSON logs and tracing, then starts. A configuration error stops the process with
exit code 2 and a message naming the variables, never their values.

Output is technical logging only (English event names): the command line is not a user
interface, so it carries no translated text.
"""

from __future__ import annotations

import asyncio
import urllib.request
from pathlib import Path
from typing import Annotated, Final, Protocol
from urllib.parse import urlsplit

import structlog
import typer
import uvicorn
from pydantic import AnyHttpUrl

from kimoko.core.config import (
    ApiSettings,
    ConfigurationError,
    Environment,
    EnvironmentSettings,
    MigrateSettings,
    PublicApiSettings,
    load,
)
from kimoko.core.observability import configure_logging, configure_tracing

app = typer.Typer(name="kimoko", no_args_is_help=True, add_completion=False)

_log = structlog.get_logger("kimoko.cli")

# Inside the container: the proxy reaches the process on the `edge` network.
DEFAULT_HOST: Final = "0.0.0.0"  # noqa: S104 - container interface, never published on the host
DEFAULT_PORT: Final = 8000
DEFAULT_HEALTHCHECK_URL: Final = "http://127.0.0.1:8000/api/v1/ready"
_LOCAL_HOSTS: Final = frozenset({"127.0.0.1", "localhost", "::1"})
CONFIGURATION_EXIT_CODE: Final = 2


class _ProcessSettings(Protocol):
    @property
    def kimoko_environment(self) -> Environment: ...
    @property
    def log_level(self) -> str: ...
    @property
    def otel_exporter_otlp_endpoint(self) -> AnyHttpUrl | None: ...


def _start(service: str, settings: _ProcessSettings) -> None:
    configure_logging(
        service,
        level=settings.log_level,
        strict=settings.kimoko_environment is Environment.TEST,
    )
    endpoint = settings.otel_exporter_otlp_endpoint
    configure_tracing(service, str(endpoint) if endpoint else None)


def _configuration_error(service: str, exc: ConfigurationError) -> typer.Exit:
    configure_logging(service)
    _log.error("configuration_error", detail=str(exc))
    return typer.Exit(CONFIGURATION_EXIT_CODE)


def _serve(application: object, host: str, port: int) -> None:
    # log_config=None keeps the JSON logging of core.observability; uvicorn's access log is
    # replaced by CorrelationMiddleware (no query string, DEP-10); no Server header.
    uvicorn.run(
        application,  # type: ignore[arg-type]  # a FastAPI application is an ASGI application
        host=host,
        port=port,
        log_config=None,
        access_log=False,
        server_header=False,
    )


@app.callback()
def _root() -> None:
    """Kimoko command line."""


@app.command("api")
def api(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    """Run the private API (`/api/v1`)."""
    from kimoko import main_api

    try:
        settings = load(ApiSettings)
    except ConfigurationError as exc:
        raise _configuration_error(main_api.SERVICE, exc) from None
    _start(main_api.SERVICE, settings)
    _serve(main_api.create_app(settings), host, port)


@app.command("public-api")
def public_api(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    """Run the public read-only API (`/public/v1`)."""
    from kimoko import main_public_api

    try:
        settings = load(PublicApiSettings)
    except ConfigurationError as exc:
        raise _configuration_error(main_public_api.SERVICE, exc) from None
    _start(main_public_api.SERVICE, settings)
    _serve(main_public_api.create_app(settings), host, port)


@app.command("worker")
def worker(
    queue: Annotated[
        list[str],
        typer.Option(help="Queues served, comma-separated or repeated (default,outbox,fixity)."),
    ],
) -> None:
    """Run a Procrastinate worker on the given queues."""
    from kimoko import worker as worker_app

    try:
        worker_plan = worker_app.plan(queue)
    except ConfigurationError as exc:
        raise _configuration_error("worker", exc) from None
    _start(worker_plan.service, worker_plan.settings)
    _log.info("worker_starting", queues=list(worker_plan.queues))
    asyncio.run(worker_app.run(worker_plan))


@app.command("migrate")
def migrate() -> None:
    """`alembic upgrade head` on kimoko_private, then kimoko_public (role app_owner)."""
    from kimoko.core.migrations import upgrade_all

    try:
        settings = load(MigrateSettings)
    except ConfigurationError as exc:
        raise _configuration_error("migrate", exc) from None
    _start("migrate", settings)
    trees = upgrade_all()
    _log.info("migrations_applied", trees=trees)


@app.command("seed-dev")
def seed_dev() -> None:
    """Fake development data; refused unless KIMOKO_ENVIRONMENT=dev (DEP-19)."""
    try:
        settings = load(EnvironmentSettings)
    except ConfigurationError as exc:
        raise _configuration_error("seed-dev", exc) from None
    _start("seed-dev", settings)
    if settings.kimoko_environment is not Environment.DEV:
        _log.error("seed_dev_refused", environment=settings.kimoko_environment.value)
        raise typer.Exit(1)
    # Organisations, users of every role, documents and canaries arrive with their tables
    # (E1 onwards, DATABASE_DESIGN.md seeds): nothing to seed in E0.
    _log.info("seed_dev_done", seeded=[])


CONTRACT_FILES: Final = {
    "private": "openapi-private.json",
    "public": "openapi-public.json",
}


def openapi_documents() -> dict[str, str]:
    """The two OpenAPI contracts, keyed by file name, as stable JSON text (CLAUDE.md §9.5).

    The applications are built around an engine that never connects: `create_async_engine` is
    lazy and no request is served, so no database, secret or configuration is needed.
    """
    import json

    from sqlalchemy.ext.asyncio import create_async_engine

    from kimoko import main_api, main_public_api

    documents: dict[str, str] = {}
    for key, factory in (("private", main_api.build_app), ("public", main_public_api.build_app)):
        engine = create_async_engine("postgresql+asyncpg://openapi.invalid/none")
        schema = factory(engine).openapi()
        documents[CONTRACT_FILES[key]] = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    return documents


@app.command("openapi")
def openapi(
    output: Annotated[Path, typer.Option(help="Directory receiving the contracts.")],
) -> None:
    """Write contracts/openapi-private.json and openapi-public.json."""
    output.mkdir(parents=True, exist_ok=True)
    for name, text in openapi_documents().items():
        (output / name).write_text(text, encoding="utf-8", newline="\n")
        typer.echo(f"{output / name}")


@app.command("healthcheck")
def healthcheck(url: str = DEFAULT_HEALTHCHECK_URL, timeout: float = 3.0) -> None:
    """Container probe: exit 0 when a local health URL answers 2xx (image HEALTHCHECK)."""
    parts = urlsplit(url)
    if parts.scheme != "http" or parts.hostname not in _LOCAL_HOSTS:
        raise typer.BadParameter("only http URLs on the local host are probed", param_hint="url")
    try:
        # Scheme and host checked above: a local plain-HTTP probe only.
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310
            status = int(response.status)
    except OSError:
        raise typer.Exit(1) from None
    if not 200 <= status < 300:
        raise typer.Exit(1)


def main() -> None:
    app()
