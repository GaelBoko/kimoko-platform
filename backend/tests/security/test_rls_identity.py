"""RLS of the E1.1 identity tables, in direct SQL as app_rw (DATABASE_DESIGN.md §4, §22; INV-5).

With app.current_org_id = A, no row of B is visible, none can be written for B, and without an
organization nothing is visible at all. E1.4 generalises this test to every tenant table.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

ORG_A = UUID("0193a1b2-0000-7000-8000-0000000000a1")
ORG_B = UUID("0193a1b2-0000-7000-8000-0000000000b1")
USER_A = UUID("0193a1b2-0000-7000-8000-0000000000a2")
USER_B = UUID("0193a1b2-0000-7000-8000-0000000000b2")
MEMBERSHIP = {
    ORG_A: UUID("0193a1b2-0000-7000-8000-0000000000a3"),
    ORG_B: UUID("0193a1b2-0000-7000-8000-0000000000b3"),
}
REGISTER = {
    ORG_A: UUID("0193a1b2-0000-7000-8000-0000000000a4"),
    ORG_B: UUID("0193a1b2-0000-7000-8000-0000000000b4"),
}
# Fixed table names, interpolated in the queries below (hence the S608 exemptions).
TENANT_TABLES = ("membership", "membership_role", "processing_register")


async def _set_org(conn: asyncpg.Connection, org: UUID | None) -> None:
    await conn.execute(
        "SELECT set_config('app.current_org_id', $1, true)", "" if org is None else str(org)
    )


async def _seed_org(conn: asyncpg.Connection, org: UUID, user: UUID) -> None:
    await _set_org(conn, org)
    await conn.execute(
        "INSERT INTO app.membership (id, organization_id, user_id) VALUES ($1, $2, $3)",
        MEMBERSHIP[org],
        org,
        user,
    )
    await conn.execute(
        "INSERT INTO app.membership_role (membership_id, organization_id, role_code)"
        " VALUES ($1, $2, 'org_admin')",
        MEMBERSHIP[org],
        org,
    )
    await conn.execute(
        "INSERT INTO app.processing_register"
        " (id, organization_id, name, purpose, legal_basis, data_categories, retention)"
        " VALUES ($1, $2, 'Comptes', 'Gestion des comptes', 'Intérêt légitime',"
        " ARRAY['identité'], '3 ans')",
        REGISTER[org],
        org,
    )


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    """app_rw inside a transaction holding two organizations, rolled back at the end."""
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    transaction = conn.transaction()
    await transaction.start()
    await conn.execute(
        "INSERT INTO app.organization (id, slug, name, hosting_country)"
        " VALUES ($1, 'org-a', 'Organisation A', 'CG'), ($2, 'org-b', 'Organisation B', 'CD')",
        ORG_A,
        ORG_B,
    )
    await conn.execute(
        "INSERT INTO app.app_user (id, keycloak_sub, display_name, email)"
        " VALUES ($1, 'sub-a', 'Membre A', 'a@example.org'),"
        " ($2, 'sub-b', 'Membre B', 'b@example.org')",
        USER_A,
        USER_B,
    )
    await _seed_org(conn, ORG_A, USER_A)
    await _seed_org(conn, ORG_B, USER_B)
    yield conn
    await transaction.rollback()
    await conn.close()


@pytest.mark.parametrize("table", TENANT_TABLES)
async def test_org_a_sees_none_of_org_b(app_rw: asyncpg.Connection, table: str):
    await _set_org(app_rw, ORG_A)
    orgs = {r[0] for r in await app_rw.fetch(f"SELECT organization_id FROM app.{table}")}  # noqa: S608
    assert orgs == {ORG_A}
    # Even when asked explicitly, B stays invisible (and cannot be counted).
    count = await app_rw.fetchval(
        f"SELECT count(*) FROM app.{table} WHERE organization_id = $1",  # noqa: S608
        ORG_B,
    )
    assert count == 0


@pytest.mark.parametrize("table", TENANT_TABLES)
async def test_without_organization_nothing_is_visible(app_rw: asyncpg.Connection, table: str):
    await _set_org(app_rw, None)
    assert await app_rw.fetchval(f"SELECT count(*) FROM app.{table}") == 0  # noqa: S608


async def test_org_a_cannot_write_for_org_b(app_rw: asyncpg.Connection):
    await _set_org(app_rw, ORG_A)
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with app_rw.transaction():
            await app_rw.execute(
                "INSERT INTO app.membership (id, organization_id, user_id)"
                " VALUES ('0193a1b2-0000-7000-8000-0000000000c3', $1, $2)",
                ORG_B,
                USER_A,
            )
    # Updates and deletes aimed at B touch no row.
    assert (
        await app_rw.execute(
            "UPDATE app.processing_register SET retention = '1 an' WHERE organization_id = $1",
            ORG_B,
        )
        == "UPDATE 0"
    )
    assert (
        await app_rw.execute("DELETE FROM app.membership_role WHERE organization_id = $1", ORG_B)
        == "DELETE 0"
    )
    # Moving a row of A to B is refused by WITH CHECK.
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with app_rw.transaction():
            await app_rw.execute(
                "UPDATE app.processing_register SET organization_id = $1 WHERE id = $2",
                ORG_B,
                REGISTER[ORG_A],
            )
