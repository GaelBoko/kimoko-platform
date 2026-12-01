"""Each role reaches only its own database (DATABASE_DESIGN.md §1, §3.1, §22; INV-3).

Checked twice: by pg_hba.conf (connection refused) and by the CONNECT right, so that neither
layer alone carries the separation.
"""

from __future__ import annotations

import asyncpg
import pytest

from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

FORBIDDEN = [
    ("app_rw", "kimoko_public"),
    ("publisher_writer", "kimoko_private"),
    ("public_reader", "kimoko_private"),
    ("keycloak", "kimoko_private"),
    ("keycloak", "kimoko_public"),
]
ALLOWED = [
    ("app_owner", "kimoko_private"),
    ("app_owner", "kimoko_public"),
    ("app_rw", "kimoko_private"),
    ("publisher_writer", "kimoko_public"),
    ("public_reader", "kimoko_public"),
]


@pytest.mark.parametrize(("role", "database"), FORBIDDEN)
async def test_connection_refused(kimoko_postgres: KimokoPostgres, role: str, database: str):
    with pytest.raises(asyncpg.InvalidAuthorizationSpecificationError):
        await asyncpg.connect(kimoko_postgres.dsn(role, database))


@pytest.mark.parametrize(("role", "database"), ALLOWED)
async def test_connection_allowed(kimoko_postgres: KimokoPostgres, role: str, database: str):
    conn = await asyncpg.connect(kimoko_postgres.dsn(role, database))
    await conn.close()


async def test_connect_right_matches_separation(kimoko_postgres: KimokoPostgres):
    conn = await asyncpg.connect(kimoko_postgres.dsn("app_owner", "kimoko_private"))
    try:
        rights = {
            (role, database): await conn.fetchval(
                "SELECT has_database_privilege($1, $2, 'CONNECT')", role, database
            )
            for role, database in FORBIDDEN + ALLOWED
        }
    finally:
        await conn.close()
    assert rights == {key: key in ALLOWED for key in FORBIDDEN + ALLOWED}


async def test_no_application_role_bypasses_rls(kimoko_postgres: KimokoPostgres):
    conn = await asyncpg.connect(kimoko_postgres.dsn("app_owner", "kimoko_private"))
    try:
        rows = await conn.fetch(
            "SELECT rolname FROM pg_roles WHERE rolname = ANY($1::text[])"
            " AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb)",
            ["app_owner", "app_rw", "publisher_writer", "public_reader", "keycloak"],
        )
    finally:
        await conn.close()
    assert rows == []
