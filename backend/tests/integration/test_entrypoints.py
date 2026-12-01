"""`kimoko migrate` and the readiness of both APIs on the real roles and databases (E0.7)."""

from __future__ import annotations

import asyncio

import asyncpg
import httpx
import pytest
from pydantic import SecretStr
from typer.testing import CliRunner

from kimoko import cli, main_api, main_public_api
from kimoko.core import db
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker


@pytest.fixture(autouse=True)
def _no_global_logging(monkeypatch):
    monkeypatch.setattr(cli, "configure_logging", lambda *a, **k: None)
    monkeypatch.setattr(cli, "configure_tracing", lambda *a, **k: None)


async def _versions(pg: KimokoPostgres) -> dict[str, str | None]:
    versions = {}
    for database in ("kimoko_private", "kimoko_public"):
        conn = await asyncpg.connect(pg.dsn("app_owner", database))
        try:
            versions[database] = await conn.fetchval(
                "SELECT version_num FROM public.alembic_version"
            )
        finally:
            await conn.close()
    return versions


def test_migrate_upgrades_both_trees(kimoko_postgres: KimokoPostgres, monkeypatch):
    pg = kimoko_postgres
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", "test")
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL", f"postgresql://app_owner@{pg.host}:{pg.port}/kimoko_private"
    )
    monkeypatch.setenv("MIGRATION_DATABASE_PASSWORD_FILE", str(pg.password_files["app_owner"]))

    first = CliRunner().invoke(cli.app, ["migrate"])
    again = CliRunner().invoke(cli.app, ["migrate"])  # idempotent: already at head

    assert (first.exit_code, again.exit_code) == (0, 0), first.output
    versions = asyncio.run(_versions(pg))
    assert all(versions.values()), versions


@pytest.mark.parametrize(
    ("module", "prefix", "role", "database"),
    [
        (main_api, "/api/v1", "app_rw", "kimoko_private"),
        (main_public_api, "/public/v1", "public_reader", "kimoko_public"),
    ],
)
async def test_ready_with_reachable_database(
    kimoko_postgres: KimokoPostgres, module, prefix, role, database
):
    pg = kimoko_postgres
    engine = db.create_engine(
        f"postgresql://{role}@{pg.host}:{pg.port}/{database}",
        SecretStr(pg.passwords[role]),
        application_name="kimoko-test",
    )
    app = module.build_app(engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get(f"{prefix}/ready")
    await engine.dispose()
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok"}}
