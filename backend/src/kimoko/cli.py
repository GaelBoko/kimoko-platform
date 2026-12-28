"""`kimoko` command line (CLAUDE.md §8.2, DEPLOYMENT.md §4: `ENTRYPOINT ["kimoko"]`).

Every process command loads its own configuration class (least privilege, `core.config`),
configures JSON logs and tracing, then starts. A configuration error stops the process with
exit code 2 and a message naming the variables, never their values.

Output is technical logging only (English event names): the command line is not a user
interface, so it carries no translated text.
"""

from __future__ import annotations

import asyncio
import re
import urllib.request
from pathlib import Path
from typing import Annotated, Final, Protocol
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import structlog
import typer
import uvicorn
from pydantic import AnyHttpUrl

from kimoko.core import db
from kimoko.core.config import (
    ApiSettings,
    AuditSettings,
    CanarySettings,
    ConfigurationError,
    Environment,
    EnvironmentSettings,
    MigrateSettings,
    PublicApiSettings,
    PublisherSettings,
    WorkerSettings,
    load,
)
from kimoko.core.observability import configure_logging, configure_tracing

app = typer.Typer(name="kimoko", no_args_is_help=True, add_completion=False)
audit_app = typer.Typer(name="audit", no_args_is_help=True, help="Business journal.")
app.add_typer(audit_app)
storage_app = typer.Typer(name="storage", no_args_is_help=True, help="Stored files.")
app.add_typer(storage_app)
ingestion_app = typer.Typer(name="ingestion", no_args_is_help=True, help="Recognised text.")
app.add_typer(ingestion_app)
publisher_app = typer.Typer(name="publisher", no_args_is_help=True, help="Public zone.")
app.add_typer(publisher_app)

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


def _serve(
    application: object, host: str, port: int, *, forwarded_allow_ips: str | None = None
) -> None:
    # log_config=None keeps the JSON logging of core.observability; uvicorn's access log is
    # replaced by CorrelationMiddleware (no query string, DEP-10); no Server header.
    # forwarded_allow_ips: the proxies whose X-Forwarded-For uvicorn trusts (None: its default).
    uvicorn.run(
        application,  # type: ignore[arg-type]  # a FastAPI application is an ASGI application
        host=host,
        port=port,
        log_config=None,
        access_log=False,
        server_header=False,
        forwarded_allow_ips=forwarded_allow_ips,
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
    _serve(
        main_public_api.create_app(settings),
        host,
        port,
        forwarded_allow_ips=settings.forwarded_allow_ips,
    )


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


_SLUG = re.compile(r"^[a-z0-9-]{2,64}$")
_COUNTRY = re.compile(r"^[A-Z]{2}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@app.command("bootstrap")
def bootstrap(
    main_org_slug: Annotated[str, typer.Option(help="Slug of the main organisation")],
    admin_email: Annotated[str, typer.Option(help="E-mail of the first administrator")],
    hosting_country: Annotated[str, typer.Option(help="ISO 3166-1 alpha-2, e.g. CG")],
    main_org_name: Annotated[str | None, typer.Option(help="Name (default: the slug)")] = None,
) -> None:
    """Main organisation, first org_admin and platform_operator (DATABASE_DESIGN §18.2).

    Idempotent. Exit code 1 when an argument is invalid or another main organisation exists.
    """
    from kimoko.main_api import keycloak_admin
    from kimoko.modules.identity.api import (
        BootstrapRequest,
        BootstrapService,
        MainOrganizationConflictError,
    )

    try:
        settings = load(ApiSettings)
    except ConfigurationError as exc:
        raise _configuration_error("bootstrap", exc) from None
    _start("bootstrap", settings)
    invalid = [
        name
        for name, value, pattern in (
            ("main-org-slug", main_org_slug, _SLUG),
            ("hosting-country", hosting_country, _COUNTRY),
            ("admin-email", admin_email, _EMAIL),
        )
        if not pattern.fullmatch(value)
    ]
    if invalid:
        _log.error("bootstrap_invalid_arguments", arguments=invalid)
        raise typer.Exit(1)
    request = BootstrapRequest(
        slug=main_org_slug,
        name=main_org_name or main_org_slug,
        hosting_country=hosting_country,
        admin_email=admin_email,
    )

    async def run() -> None:
        engine = db.create_engine(
            settings.private_database_url,
            settings.private_database_password_file,
            application_name="kimoko-bootstrap",
        )
        try:
            async with httpx.AsyncClient(follow_redirects=False) as http:
                service = BootstrapService(
                    db.session_factory(engine), keycloak_admin(settings, http)
                )
                await service.run(request)
        finally:
            await engine.dispose()

    try:
        asyncio.run(run())
    except MainOrganizationConflictError:
        _log.error("bootstrap_main_organization_conflict", slug=main_org_slug)
        raise typer.Exit(1) from None


@app.command("seed-dev")
def seed_dev() -> None:
    """Fake development data; refused unless KIMOKO_ENVIRONMENT=dev (DEP-19).

    E11.8: the canary organisation (`bootstrap-canary` with its defaults). The rest of
    DATABASE_DESIGN.md §18.3 (two organisations, every role, every state) is still to come."""
    try:
        settings = load(EnvironmentSettings)
    except ConfigurationError as exc:
        raise _configuration_error("seed-dev", exc) from None
    _start("seed-dev", settings)
    if settings.kimoko_environment is not Environment.DEV:
        _log.error("seed_dev_refused", environment=settings.kimoko_environment.value)
        raise typer.Exit(1)
    _bootstrap_canary("seed-dev", CANARY_DEFAULT_SLUG, CANARY_DEFAULT_NAME)
    _log.info("seed_dev_done", seeded=["canary_organization"])


CANARY_DEFAULT_SLUG: Final = "canari"
CANARY_DEFAULT_NAME: Final = "Organisation canari"
# SEC-19 in production arrives with E15.6 (MFA, sealed OpenBao, daily probe); never in `test`.
CANARY_ENVIRONMENTS: Final = frozenset({Environment.DEV, Environment.STAGING})
# Not the 10 s of the preview (ADR 0029): a one-off command whose first render loads the fonts.
CANARY_RENDER_TIMEOUT_SECONDS: Final = 60
CANARY_MAX_PAGE_BYTES: Final = 1024 * 1024  # one short text block


@app.command("bootstrap-canary")
def bootstrap_canary(
    slug: Annotated[str, typer.Option(help="Slug of the canary organisation.")] = (
        CANARY_DEFAULT_SLUG
    ),
    name: Annotated[str, typer.Option(help="Name of the canary organisation.")] = (
        CANARY_DEFAULT_NAME
    ),
) -> None:
    """The canary organisation and its private document (E11.8, SEC-19); dev and staging only.

    Idempotent. Exit code 0 when ready, 1 when refused (environment, no main organisation:
    run `kimoko bootstrap` first), 2 for a configuration error or invalid arguments."""
    if _SLUG.fullmatch(slug) is None or not name.strip():
        raise typer.BadParameter("slug: [a-z0-9-]{2,64}; name: not empty")
    try:
        settings = load(EnvironmentSettings)
    except ConfigurationError as exc:
        raise _configuration_error("bootstrap-canary", exc) from None
    _start("bootstrap-canary", settings)
    if settings.kimoko_environment not in CANARY_ENVIRONMENTS:
        _log.error("bootstrap_canary_refused", environment=settings.kimoko_environment.value)
        raise typer.Exit(1)
    _bootstrap_canary("bootstrap-canary", slug, name.strip())


def _bootstrap_canary(service: str, slug: str, name: str) -> None:
    from importlib import metadata

    from kimoko.modules.admin.api import CanaryOrganizationService, CanaryRequest
    from kimoko.modules.archiving.api import (
        PageArchiveService,
        PageSealer,
        VeraPdfValidator,
        WeasyPrintRenderer,
    )
    from kimoko.modules.identity.api import MainOrganizationMissingError
    from kimoko.modules.storage import api as storage

    try:
        settings = load(CanarySettings)
    except ConfigurationError as exc:
        raise _configuration_error(service, exc) from None

    async def run() -> None:
        engine = db.create_engine(
            settings.private_database_url,
            settings.private_database_password_file,
            application_name="kimoko-bootstrap-canary",
        )
        store = storage.object_store(settings)
        provider = storage.key_provider(settings)
        keys = storage.OrganizationKeys(provider)
        renderer = WeasyPrintRenderer(workers=1, timeout_seconds=CANARY_RENDER_TIMEOUT_SECONDS)
        try:
            archive = PageArchiveService(
                db.session_factory(engine),
                store=store,
                keys=keys,
                downloads=storage.FileDownloads(store, keys),
                renderer=renderer,
                validator=VeraPdfValidator(
                    concurrency=1, timeout_seconds=CANARY_RENDER_TIMEOUT_SECONDS
                ),
                tokens=None,  # archive_reviewed: no preview, no token
                sealer=PageSealer(
                    store=store,
                    provider=provider,
                    software_version=metadata.version("kimoko"),
                    renderer=f"weasyprint-{metadata.version('weasyprint')}",
                ),
                max_page_bytes=CANARY_MAX_PAGE_BYTES,
                timeout_seconds=CANARY_RENDER_TIMEOUT_SECONDS,
            )
            service = CanaryOrganizationService(db.session_factory(engine), archive)
            await service.run(CanaryRequest(slug=slug, name=name))
        finally:
            renderer.close()
            await engine.dispose()

    try:
        asyncio.run(run())
    except MainOrganizationMissingError:
        _log.error("bootstrap_canary_main_organization_missing")
        raise typer.Exit(1) from None


CHAIN_BROKEN_EXIT_CODE: Final = 1


@audit_app.command("verify")
def audit_verify(
    org: Annotated[
        list[str] | None, typer.Option(help="Slug of an organisation (repeatable).")
    ] = None,
    platform: Annotated[bool, typer.Option(help="Verify the `platform` chain.")] = False,
    all_chains: Annotated[
        bool, typer.Option("--all", help="Every organisation, then the `platform` chain.")
    ] = False,
) -> None:
    """Recompute journal chains and journal `AUDIT_CHAIN_VERIFIED` in each (E2.2a, INV-6).

    Exit code 0 when every chain is valid, 1 when one is broken (logged as `audit_chain_broken`,
    with the first broken `seq`), 2 for a configuration error or an unknown slug.
    """
    from kimoko.core.audit import AuditChainVerifier, ChainVerification
    from kimoko.modules.identity.api import OrganizationDirectory

    slugs = list(org or [])
    if all_chains == bool(slugs or platform):  # exactly one of: --all, or a list of chains
        raise typer.BadParameter("give --org and/or --platform, or --all alone")
    try:
        settings = load(AuditSettings)
    except ConfigurationError as exc:
        raise _configuration_error("audit-verify", exc) from None
    _start("audit-verify", settings)

    async def run() -> list[ChainVerification]:
        engine = db.create_engine(
            settings.private_database_url,
            settings.private_database_password_file,
            application_name="kimoko-audit-verify",
        )
        try:
            sessions = db.session_factory(engine)
            directory = OrganizationDirectory(sessions)
            if all_chains:
                targets: list[UUID | None] = [o.id for o in await directory.all()]
                targets.append(None)
            else:
                targets = []
                for slug in slugs:
                    found = await directory.by_slug(slug)
                    if found is None:
                        _log.error("audit_verify_unknown_organization", slug=slug)
                        raise typer.Exit(CONFIGURATION_EXIT_CODE)
                    targets.append(found.id)
                if platform:
                    targets.append(None)
            verifier = AuditChainVerifier(sessions)
            return [await verifier.verify(target) for target in targets]
        finally:
            await engine.dispose()

    results = asyncio.run(run())
    for result in results:
        if result.valid:
            _log.info(
                "audit_chain_verified",
                chain_id=result.chain_id,
                entries_checked=result.entries_checked,
                last_seq=result.last_seq,
            )
        else:
            _log.error(
                "audit_chain_broken",
                chain_id=result.chain_id,
                broken_seq=result.broken_seq,
                reason=result.reason,
                entries_checked=result.entries_checked,
            )
    if not all(result.valid for result in results):
        raise typer.Exit(CHAIN_BROKEN_EXIT_CODE)


@storage_app.command("verify-file")
def storage_verify_file(
    org: Annotated[str, typer.Option(help="Slug of the organisation.")],
    file_id: Annotated[UUID, typer.Option(help="Identifier of the `file_object`.")],
) -> None:
    """Check one stored object: decrypt, hash, compare with the recorded SHA-256 (E3.6, DB-06).

    Records a `fixity_check` and journals it. Exit code 0 when the object is intact, 1 when it is
    missing, unreadable or altered (or the check could not run), 2 for a configuration error,
    an unknown slug or file.
    """
    from kimoko.core.audit import AuditActor
    from kimoko.core.db import DbScope, UnitOfWork
    from kimoko.core.errors import KimokoError
    from kimoko.modules.identity.api import OrganizationDirectory
    from kimoko.modules.storage.api import (
        FixityService,
        OrganizationKeys,
        UnsupportedEncryptionError,
        key_provider,
        object_store,
    )

    try:
        settings = load(WorkerSettings)
    except ConfigurationError as exc:
        raise _configuration_error("storage-verify-file", exc) from None
    _start("storage-verify-file", settings)

    async def run() -> bool:
        engine = db.create_engine(
            settings.private_database_url,
            settings.private_database_password_file,
            application_name="kimoko-storage-verify-file",
        )
        try:
            sessions = db.session_factory(engine)
            found = await OrganizationDirectory(sessions).by_slug(org)
            if found is None:
                _log.error("storage_verify_unknown_organization", slug=org)
                raise typer.Exit(CONFIGURATION_EXIT_CODE)
            service = FixityService(
                object_store(settings), OrganizationKeys(key_provider(settings))
            )
            try:
                async with UnitOfWork(sessions, DbScope.for_organization(found.id)) as uow:
                    result = await service.check(
                        uow, AuditActor.system_actor("system:fixity-cli"), found.id, file_id
                    )
            except (KimokoError, UnsupportedEncryptionError) as exc:
                _log.error("storage_verify_unavailable", file_id=str(file_id), reason=str(exc))
                raise typer.Exit(CONFIGURATION_EXIT_CODE) from None
            _log.info("fixity_checked", file_id=str(file_id), outcome=result.outcome)
            return result.ok
        finally:
            await engine.dispose()

    if not asyncio.run(run()):
        raise typer.Exit(CHAIN_BROKEN_EXIT_CODE)


@storage_app.command("fixity-sweep")
def storage_fixity_sweep(
    org: Annotated[str, typer.Option(help="Slug of the organisation.")],
    copy: Annotated[
        list[str] | None,
        typer.Option(help="primary or replica (repeatable; default: every configured copy)."),
    ] = None,
    page: Annotated[UUID | None, typer.Option(help="Only this archived page.")] = None,
    every: Annotated[bool, typer.Option("--all", help="Every archived page.")] = False,
) -> None:
    """Check the archived pages on each copy now, as `storage.fixity_sweep` does (E13.2a, ADR 0092).

    Without `--page` or `--all`, the share of the day (least recently checked first). Each file
    gets a `fixity_check` and a journal entry; a failure raises the alert. Exit code 0 when every
    page checked is intact, 1 otherwise, 2 for a configuration error or an unknown slug.
    """
    from kimoko.modules.admin.tasks import fixity_sweeps
    from kimoko.modules.identity.api import OrganizationDirectory

    if page is not None and every:
        raise typer.BadParameter("give --page or --all, not both")
    try:
        settings = load(WorkerSettings)
    except ConfigurationError as exc:
        raise _configuration_error("storage-fixity-sweep", exc) from None
    _start("storage-fixity-sweep", settings)

    async def run() -> bool:
        engine = db.create_engine(
            settings.private_database_url,
            settings.private_database_password_file,
            application_name="kimoko-storage-fixity-sweep",
        )
        try:
            sessions = db.session_factory(engine)
            found = await OrganizationDirectory(sessions).by_slug(org)
            if found is None:
                _log.error("fixity_sweep_unknown_organization", slug=org)
                raise typer.Exit(CONFIGURATION_EXIT_CODE)
            try:
                sweeps = fixity_sweeps(sessions, settings, copy)
            except ConfigurationError as exc:
                raise _configuration_error("storage-fixity-sweep", exc) from None
            intact = True
            for sweep in sweeps:
                pages = [page] if page is not None else await sweep.due(found.id, every=every)
                intact = (await sweep.run(found.id, page_ids=pages)).ok and intact
            return intact
        finally:
            await engine.dispose()

    if not asyncio.run(run()):
        raise typer.Exit(CHAIN_BROKEN_EXIT_CODE)


@ingestion_app.command("rerun")
def ingestion_rerun(
    org: Annotated[str, typer.Option(help="Slug of the organisation.")],
    document: Annotated[UUID | None, typer.Option(help="Only the pages of this document.")] = None,
    page: Annotated[UUID | None, typer.Option(help="Only this page.")] = None,
    limit: Annotated[int | None, typer.Option(min=1, help="At most this many pages.")] = None,
    dry_run: Annotated[bool, typer.Option(help="Count the pages, ask for nothing.")] = False,
) -> None:
    """Ask for the recognised text of archived pages to be made again (E6.4, `ingestion.rerun_ocr`).

    Queues one task per archived page of the organisation (all, one document or one page); a task
    adds a text only for an engine or a version that has not read the block yet, and never touches
    the page, its seal or the archive. The command reads no content. Exit code 0 when queued
    (or counted), 2 for a configuration error or an unknown slug.
    """
    from kimoko.modules.identity.api import OrganizationDirectory
    from kimoko.modules.ingestion.api import RecognitionRequests

    try:
        settings = load(WorkerSettings)
    except ConfigurationError as exc:
        raise _configuration_error("ingestion-rerun", exc) from None
    _start("ingestion-rerun", settings)

    async def run() -> int:
        engine = db.create_engine(
            settings.private_database_url,
            settings.private_database_password_file,
            application_name="kimoko-ingestion-rerun",
        )
        try:
            sessions = db.session_factory(engine)
            found = await OrganizationDirectory(sessions).by_slug(org)
            if found is None:
                _log.error("ingestion_rerun_unknown_organization", slug=org)
                raise typer.Exit(CONFIGURATION_EXIT_CODE)
            report = await RecognitionRequests(sessions).request(
                found.id, document_id=document, page_id=page, limit=limit, dry_run=dry_run
            )
            return report.pages
        finally:
            await engine.dispose()

    pages = asyncio.run(run())
    _log.info("recognition_requested", pages=pages, dry_run=dry_run)


REBUILD_INCOMPLETE_EXIT_CODE: Final = 1


@publisher_app.command("rebuild")
def publisher_rebuild(
    org: Annotated[str, typer.Option(help="Slug of the organisation.")],
) -> None:
    """Rebuild the public zone of an organisation from the private zone (E11.3c, ADR 0073).

    Run in `worker-publisher`, the only process holding the public-zone credentials. Every
    `published` publication is made again and checked against its recorded hashes; what is no
    longer published leaves `pub` and the bucket `public`. Exit code 0 when complete, 1 when a
    publication could not be made again (left as it was), 2 for a configuration error or an
    unknown slug.
    """
    from kimoko.modules.identity.api import OrganizationDirectory
    from kimoko.modules.publication.providers.public_copy_maker import PublicCopyMaker
    from kimoko.modules.publication.publisher.handlers import publish_tools
    from kimoko.modules.publication.publisher.rebuild import rebuild_organization
    from kimoko.modules.publication.publisher.zone import open_public_zone

    try:
        settings = load(PublisherSettings)
    except ConfigurationError as exc:
        raise _configuration_error("publisher-rebuild", exc) from None
    _start("publisher-rebuild", settings)

    async def run() -> bool:
        engine = db.create_engine(
            settings.private_database_url,
            settings.private_database_password_file,
            application_name="kimoko-publisher-rebuild",
        )
        zone = open_public_zone(settings, pool_size=2)
        maker = PublicCopyMaker()
        try:
            await zone.check()
            sessions = db.session_factory(engine)
            found = await OrganizationDirectory(sessions).by_slug(org)
            if found is None:
                _log.error("publisher_rebuild_unknown_organization", slug=org)
                raise typer.Exit(CONFIGURATION_EXIT_CODE)
            report = await rebuild_organization(
                sessions, zone, publish_tools(settings, maker), found.id
            )
            return report.complete
        finally:
            maker.close()
            await zone.close()
            await engine.dispose()

    if not asyncio.run(run()):
        raise typer.Exit(REBUILD_INCOMPLETE_EXIT_CODE)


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


@app.command("worker-healthcheck")
def worker_healthcheck() -> None:
    """Worker container probe: exit 0 when the heartbeat file is fresh (DEP-04)."""
    from kimoko.core import heartbeat

    if not heartbeat.is_alive():
        raise typer.Exit(1)


def main() -> None:
    app()
