"""RLS of **every** tenant table, generated from the catalogue (DATABASE_DESIGN.md §4, §22; INV-5).

Direct SQL as `app_rw`. A table of schema `app` that carries `organization_id` must have ENABLE
and FORCE, the policy `tenant_isolation` in its exact shape, and a seeder in
`tests/fixtures/tenants.py`; then, for each one: with `app.current_org_id` = A no row of B is
visible, countable or writable; without organisation, in the platform context (DB-04) and in the
personal scope (H-25, except one's own memberships) nothing is visible.
Replaces `test_rls_identity.py` (E1.1), as announced there.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import asyncpg
import pytest

from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import (
    EXTRA_READ_POLICIES,
    GLOBAL_ROW_POLICIES,
    GLOBAL_TABLES,
    ORG_A,
    ORG_B,
    PLATFORM_ROW_POLICIES,
    RESTRICTIVE_POLICIES,
    SEEDERS,
    USERS,
    seed_two_organizations,
    set_scope,
    tenant_tables,
)

pytestmark = pytest.mark.docker

# Table names come from SEEDERS (fixed), interpolated below: hence the S608 exemptions.
TABLES = tuple(SEEDERS)
ISOLATION = "(organization_id = app.current_org())"


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    """app_rw inside a transaction holding A and B, rolled back at the end."""
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    transaction = conn.transaction()
    await transaction.start()
    await seed_two_organizations(conn)
    yield conn
    await transaction.rollback()
    await conn.close()


async def _organizations(conn: asyncpg.Connection, table: str) -> set[object]:
    rows = await conn.fetch(f"SELECT organization_id FROM app.{table}")  # noqa: S608
    return {row[0] for row in rows}


def _global(table: str) -> set[object]:
    """The rows without organisation a table shares with everyone (§4.4): `None`, or nothing."""
    return {None} if table in GLOBAL_ROW_POLICIES else set()


# --- Catalogue -------------------------------------------------------------------------------


async def test_every_tenant_table_is_covered(app_rw: asyncpg.Connection):
    found = await tenant_tables(app_rw)
    assert found == set(SEEDERS), "Add a seeder in tests/fixtures/tenants.py for each table"


async def test_every_other_table_is_a_known_global_table(app_rw: asyncpg.Connection):
    rows = await app_rw.fetch(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'app' AND c.relkind IN ('r', 'p')"
    )
    others = {row[0] for row in rows} - await tenant_tables(app_rw)
    assert others == GLOBAL_TABLES, "A global table is a decision: DATABASE_DESIGN.md §4.3"


@pytest.mark.parametrize("table", TABLES)
async def test_rls_is_enabled_forced_and_isolating(app_rw: asyncpg.Connection, table: str):
    enabled, forced = await app_rw.fetchrow(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
        " WHERE oid = ('app.' || $1)::regclass",
        table,
    )
    assert (enabled, forced) == (True, True)
    policies = {
        row["polname"]: row
        for row in await app_rw.fetch(
            "SELECT polname, polcmd::text AS polcmd, polpermissive,"
            " pg_get_expr(polqual, polrelid) AS using_expr,"
            " pg_get_expr(polwithcheck, polrelid) AS check_expr"
            " FROM pg_policy WHERE polrelid = ('app.' || $1)::regclass",
            table,
        )
    }
    # A table with global reference rows (§4.4) has two exact policies instead of
    # `tenant_isolation`:
    # everybody reads the global rows, an organisation writes only its own.
    if table in GLOBAL_ROW_POLICIES:
        assert "tenant_isolation" not in policies
        for name, (command, expression) in GLOBAL_ROW_POLICIES[table].items():
            shared = policies.pop(name)
            assert shared["polpermissive"] is True
            assert shared["polcmd"] == command
            assert shared["using_expr"] == expression
            assert shared["check_expr"] in (None, expression)
    else:
        isolation = policies.pop("tenant_isolation")
        assert isolation["polcmd"] == "*"  # every command
        assert isolation["using_expr"] == isolation["check_expr"] == ISOLATION
    # A platform-row policy (DB-04) has its exact shape, on every command.
    for name, expression in PLATFORM_ROW_POLICIES.get(table, {}).items():
        platform = policies.pop(name)
        assert platform["polcmd"] == "*"
        assert platform["using_expr"] == platform["check_expr"] == expression
    # A restrictive policy (E2.6) is listed with its exact shape: it can only narrow.
    for name, (command, expression) in RESTRICTIVE_POLICIES.get(table, {}).items():
        restrictive = policies.pop(name)
        assert restrictive["polpermissive"] is False
        assert restrictive["polcmd"] == command
        assert restrictive["using_expr"] == expression
        assert restrictive["check_expr"] in (None, expression)
    # Any other policy is permissive, read-only and listed (H-25): it can widen reads, never
    # writes.
    assert set(policies) <= EXTRA_READ_POLICIES.get(table, frozenset())  # none left otherwise
    assert all(policy["polcmd"] == "r" for policy in policies.values())
    assert all(policy["polpermissive"] for policy in policies.values())


async def test_app_rw_neither_bypasses_nor_owns(app_rw: asyncpg.Connection):
    bypass = await app_rw.fetchval("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user")
    assert bypass is False
    owned = await app_rw.fetchval(
        "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'app' AND c.relowner = (SELECT oid FROM pg_roles"
        "   WHERE rolname = current_user)"
    )
    assert owned == 0


# --- Rows ------------------------------------------------------------------------------------


@pytest.mark.parametrize("table", TABLES)
async def test_org_a_sees_and_counts_none_of_org_b(app_rw: asyncpg.Connection, table: str):
    await set_scope(app_rw, org=ORG_A, user=USERS[ORG_A])
    assert await _organizations(app_rw, table) == {ORG_A} | _global(table)
    count = await app_rw.fetchval(
        f"SELECT count(*) FROM app.{table} WHERE organization_id = $1",  # noqa: S608
        ORG_B,
    )
    assert count == 0


@pytest.mark.parametrize("table", TABLES)
async def test_org_a_cannot_write_for_org_b(app_rw: asyncpg.Connection, table: str):
    await set_scope(app_rw, org=ORG_A, user=USERS[ORG_A])
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with app_rw.transaction():
            await SEEDERS[table](app_rw, ORG_B)  # WITH CHECK refuses the row
    can_update, can_delete = await app_rw.fetchrow(
        "SELECT has_table_privilege(('app.' || $1)::regclass, 'UPDATE'),"
        " has_table_privilege(('app.' || $1)::regclass, 'DELETE')",
        table,
    )
    if can_update:
        updated = await app_rw.execute(
            f"UPDATE app.{table} SET organization_id = organization_id"  # noqa: S608
            " WHERE organization_id = $1",
            ORG_B,
        )
        assert updated == "UPDATE 0"
        # Moving a row of A to B is refused by WITH CHECK. The seeded archived page is left out:
        # the immutability trigger (INV-1, BEFORE UPDATE) refuses it first with `page_sealed`,
        # which would hide the policy under test.
        movable = " WHERE state = 'draft'" if table == "page" else ""
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with app_rw.transaction():
                await app_rw.execute(
                    f"UPDATE app.{table} SET organization_id = $1{movable}",  # noqa: S608
                    ORG_B,
                )
    if can_delete:
        deleted = await app_rw.execute(
            f"DELETE FROM app.{table} WHERE organization_id = $1",  # noqa: S608
            ORG_B,
        )
        assert deleted == "DELETE 0"


@pytest.mark.parametrize("table", TABLES)
async def test_without_organization_nothing_is_visible(app_rw: asyncpg.Connection, table: str):
    await set_scope(app_rw, user=USERS[ORG_A])
    assert await _organizations(app_rw, table) == _global(table)


@pytest.mark.parametrize("table", TABLES)
async def test_platform_context_sees_no_tenant_row(app_rw: asyncpg.Connection, table: str):
    """DB-04: even with an organisation set by mistake, the platform context sees nothing."""
    await set_scope(app_rw, user=USERS[ORG_A], platform=True)
    assert await _organizations(app_rw, table) == _global(table)
    await set_scope(app_rw, org=ORG_A, user=USERS[ORG_A], platform=True)
    assert await app_rw.fetchval("SELECT app.current_org()") is None
    assert await _organizations(app_rw, table) == _global(table)
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with app_rw.transaction():
            await SEEDERS[table](app_rw, ORG_A)


@pytest.mark.parametrize("table", TABLES)
async def test_personal_scope_sees_only_own_memberships(app_rw: asyncpg.Connection, table: str):
    """H-25: only one's own memberships and their roles, and only where a policy allows it."""
    await set_scope(app_rw, user=USERS[ORG_A], personal=True)
    expected = ({ORG_A} if table in EXTRA_READ_POLICIES else set()) | _global(table)
    assert await _organizations(app_rw, table) == expected
