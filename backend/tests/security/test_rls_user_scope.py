"""Personal scope (H-25, ADR 0013): a user reads their own memberships, nothing else.

Direct SQL as app_rw. The policy `own_membership` is SELECT only and applies only with
`app.user_scope = 'on'` and no active organization; organization transactions are unchanged.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

ORG_A = UUID("0193a1b2-0000-7000-8000-0000000001a1")
ORG_B = UUID("0193a1b2-0000-7000-8000-0000000001b1")
# USER_X is a member of A and B; USER_Y of B only.
USER_X = UUID("0193a1b2-0000-7000-8000-0000000001c1")
USER_Y = UUID("0193a1b2-0000-7000-8000-0000000001c2")
MEMBERSHIPS = (
    (UUID("0193a1b2-0000-7000-8000-0000000001d1"), ORG_A, USER_X, "org_admin"),
    (UUID("0193a1b2-0000-7000-8000-0000000001d2"), ORG_B, USER_X, "author"),
    (UUID("0193a1b2-0000-7000-8000-0000000001d3"), ORG_B, USER_Y, "visitor"),
)
TABLES = ("membership", "membership_role")


async def _scope(
    conn: asyncpg.Connection, *, org: UUID | None, user: UUID | None, personal: bool
) -> None:
    await conn.execute(
        "SELECT set_config('app.current_org_id', $1, true),"
        " set_config('app.current_user_id', $2, true),"
        " set_config('app.user_scope', $3, true)",
        "" if org is None else str(org),
        "" if user is None else str(user),
        "on" if personal else "",
    )


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    transaction = conn.transaction()
    await transaction.start()
    await conn.execute(
        "INSERT INTO app.organization (id, slug, name, hosting_country)"
        " VALUES ($1, 'perso-a', 'Organisation A', 'CG'), ($2, 'perso-b', 'Organisation B', 'CD')",
        ORG_A,
        ORG_B,
    )
    await conn.execute(
        "INSERT INTO app.app_user (id, keycloak_sub, display_name, email)"
        " VALUES ($1, 'sub-x', 'Membre X', 'x@example.org'),"
        " ($2, 'sub-y', 'Membre Y', 'y@example.org')",
        USER_X,
        USER_Y,
    )
    for membership, org, user, role in MEMBERSHIPS:
        await _scope(conn, org=org, user=None, personal=False)
        await conn.execute(
            "INSERT INTO app.membership (id, organization_id, user_id) VALUES ($1, $2, $3)",
            membership,
            org,
            user,
        )
        await conn.execute(
            "INSERT INTO app.membership_role (membership_id, organization_id, role_code)"
            " VALUES ($1, $2, $3)",
            membership,
            org,
            role,
        )
    yield conn
    await transaction.rollback()
    await conn.close()


async def test_user_reads_own_memberships_in_every_organization(app_rw: asyncpg.Connection):
    await _scope(app_rw, org=None, user=USER_X, personal=True)
    rows = await app_rw.fetch("SELECT organization_id, user_id FROM app.membership")
    assert {(r[0], r[1]) for r in rows} == {(ORG_A, USER_X), (ORG_B, USER_X)}
    roles = await app_rw.fetch("SELECT organization_id, role_code FROM app.membership_role")
    assert {(r[0], r[1]) for r in roles} == {(ORG_A, "org_admin"), (ORG_B, "author")}


async def test_user_never_reads_the_memberships_of_others(app_rw: asyncpg.Connection):
    await _scope(app_rw, org=None, user=USER_Y, personal=True)
    count = await app_rw.fetchval("SELECT count(*) FROM app.membership WHERE user_id = $1", USER_X)
    assert count == 0
    assert await app_rw.fetchval("SELECT count(*) FROM app.membership_role") == 1


@pytest.mark.parametrize("table", TABLES)
async def test_personal_scope_needs_flag_user_and_no_organization(
    app_rw: asyncpg.Connection, table: str
):
    query = f"SELECT count(*) FROM app.{table}"  # noqa: S608 - fixed table names
    # A user without the flag (forgotten scope) sees nothing.
    await _scope(app_rw, org=None, user=USER_X, personal=False)
    assert await app_rw.fetchval(query) == 0
    # The flag without a user (authentication lookup) sees nothing.
    await _scope(app_rw, org=None, user=None, personal=True)
    assert await app_rw.fetchval(query) == 0
    # With an organization, the flag adds nothing: B is still invisible from A.
    await _scope(app_rw, org=ORG_A, user=USER_X, personal=True)
    orgs = {r[0] for r in await app_rw.fetch(f"SELECT organization_id FROM app.{table}")}  # noqa: S608
    assert orgs == {ORG_A}


async def test_personal_scope_cannot_write(app_rw: asyncpg.Connection):
    await _scope(app_rw, org=None, user=USER_X, personal=True)
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with app_rw.transaction():
            await app_rw.execute(
                "INSERT INTO app.membership (id, organization_id, user_id)"
                " VALUES ('0193a1b2-0000-7000-8000-0000000001e1', $1, $2)",
                ORG_A,
                USER_Y,
            )
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with app_rw.transaction():
            await app_rw.execute(
                "INSERT INTO app.membership_role (membership_id, organization_id, role_code)"
                " VALUES ($1, $2, 'archivist')",
                MEMBERSHIPS[0][0],
                ORG_A,
            )
    own = MEMBERSHIPS[0][0]
    assert (
        await app_rw.execute("UPDATE app.membership SET revoked_at = now() WHERE id = $1", own)
        == "UPDATE 0"
    )
    assert (
        await app_rw.execute("DELETE FROM app.membership_role WHERE membership_id = $1", own)
        == "DELETE 0"
    )
