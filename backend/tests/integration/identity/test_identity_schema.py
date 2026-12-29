"""E1.1 identity tables, checked at head as the roles that use them.

DATABASE_DESIGN.md §3.2 (rights of app_rw), §6 (tables), §18.1 (roles), DB-08. Every test runs
in a transaction rolled back at the end, so the shared database stays empty.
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
USER = UUID("0193a1b2-0000-7000-8000-000000000001")
MEMBERSHIP = UUID("0193a1b2-0000-7000-8000-000000000101")

IDENTITY_TABLES = (
    "organization",
    "app_user",
    "role",
    "membership",
    "membership_role",
    "platform_role",
    "processing_register",
)

# §3.2: (SELECT, INSERT, UPDATE, DELETE) of app_rw.
EXPECTED_RIGHTS = {
    "organization": (True, True, True, False),
    "app_user": (True, True, True, False),
    "role": (True, False, False, False),
    "membership": (True, True, True, False),
    "membership_role": (True, True, True, True),
    "platform_role": (True, True, True, True),
    "processing_register": (True, True, True, True),  # E13.5a: replaced by diff
}


@pytest.fixture
async def owner(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_owner", "kimoko_private"))
    transaction = conn.transaction()
    await transaction.start()
    yield conn
    await transaction.rollback()
    await conn.close()


async def _seed(conn: asyncpg.Connection) -> None:
    await conn.execute(
        "INSERT INTO app.organization (id, slug, name, is_main, hosting_country)"
        " VALUES ($1, 'org-a', 'Organisation A', true, 'CG'),"
        " ($2, 'org-b', 'Organisation B', false, 'CD')",
        ORG_A,
        ORG_B,
    )
    await conn.execute(
        "INSERT INTO app.app_user (id, keycloak_sub, display_name, email)"
        " VALUES ($1, 'sub-1', 'Membre fictif', 'membre@example.org')",
        USER,
    )


async def _as_org(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))


async def test_roles_are_reference_data(owner: asyncpg.Connection):
    rows = await owner.fetch("SELECT code, scope, available_from_phase FROM app.role ORDER BY code")
    assert [tuple(r) for r in rows] == [
        ("archivist", "organization", 1),
        ("author", "organization", 1),
        ("central_supervisor", "platform", 1),
        ("guest_contributor", "document", 1),
        ("org_admin", "organization", 1),
        ("platform_operator", "platform", 1),
        ("validator", "organization", 2),
        ("visitor", "organization", 1),
    ]


async def test_app_rw_rights_match_the_matrix(owner: asyncpg.Connection):
    rights = {
        table: tuple(
            await owner.fetchrow(
                "SELECT has_table_privilege('app_rw', $1, 'SELECT'),"
                " has_table_privilege('app_rw', $1, 'INSERT'),"
                " has_table_privilege('app_rw', $1, 'UPDATE'),"
                " has_table_privilege('app_rw', $1, 'DELETE')",
                f"app.{table}",
            )
        )
        for table in IDENTITY_TABLES
    }
    assert rights == EXPECTED_RIGHTS
    public_grants = await owner.fetchval(
        "SELECT count(*) FROM pg_class c, aclexplode(c.relacl) a"
        " WHERE c.relnamespace = 'app'::regnamespace AND a.grantee = 0"
    )
    assert public_grants == 0


async def test_rls_is_enabled_and_forced_on_tenant_tables(owner: asyncpg.Connection):
    rows = await owner.fetch(
        "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class"
        " WHERE relnamespace = 'app'::regnamespace AND relkind = 'r' AND relname = ANY($1)",
        list(IDENTITY_TABLES),
    )
    secured = {r["relname"] for r in rows if r["relrowsecurity"] and r["relforcerowsecurity"]}
    # Global tables of §4.3 have no RLS; the three tables with organization_id have it.
    assert secured == {"membership", "membership_role", "processing_register"}


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        (
            "INSERT INTO app.organization (id, slug, name, hosting_country)"
            " VALUES ('0193a1b2-0000-7000-8000-0000000000c1', 'Bad Slug', 'X', 'CG')",
            "ck_organization_slug",
        ),
        (
            "INSERT INTO app.organization (id, slug, name, hosting_country)"
            " VALUES ('0193a1b2-0000-7000-8000-0000000000c1', 'org-c', 'X', 'cg')",
            "ck_organization_hosting_country",
        ),
        (
            "INSERT INTO app.organization (id, slug, name, hosting_country, settings)"
            " VALUES ('0193a1b2-0000-7000-8000-0000000000c1', 'org-c', 'X', 'CG', '[]')",
            "ck_organization_settings_object",
        ),
        (
            "INSERT INTO app.organization (id, slug, name, is_main, hosting_country)"
            " VALUES ('0193a1b2-0000-7000-8000-0000000000c1', 'org-c', 'X', true, 'CG')",
            "uq_organization_one_main",
        ),
        (
            "INSERT INTO app.app_user (id, keycloak_sub, display_name, email, orcid)"
            " VALUES ('0193a1b2-0000-7000-8000-000000000002', 'sub-2', 'X', 'x@example.org',"
            " '0000-0001-2345-678')",
            "ck_app_user_orcid",
        ),
        (
            "INSERT INTO app.app_user (id, keycloak_sub, display_name, email)"
            " VALUES ('0193a1b2-0000-7000-8000-000000000002', 'sub-1', 'X', 'x@example.org')",
            "uq_app_user_keycloak_sub",
        ),
    ],
)
async def test_constraints(owner: asyncpg.Connection, statement: str, constraint: str):
    await _seed(owner)
    with pytest.raises(asyncpg.IntegrityConstraintViolationError) as error:
        async with owner.transaction():
            await owner.execute(statement)
    assert error.value.constraint_name == constraint


async def test_membership_role_stays_in_the_membership_organization(owner: asyncpg.Connection):
    # DB-08: organization_id is copied for the RLS and cannot diverge from the membership.
    await _seed(owner)
    await _as_org(owner, ORG_A)
    await owner.execute(
        "INSERT INTO app.membership (id, organization_id, user_id) VALUES ($1, $2, $3)",
        MEMBERSHIP,
        ORG_A,
        USER,
    )
    await owner.execute(
        "INSERT INTO app.membership_role (membership_id, organization_id, role_code)"
        " VALUES ($1, $2, 'author')",
        MEMBERSHIP,
        ORG_A,
    )
    await _as_org(owner, ORG_B)
    with pytest.raises(asyncpg.ForeignKeyViolationError) as error:
        async with owner.transaction():
            await owner.execute(
                "INSERT INTO app.membership_role (membership_id, organization_id, role_code)"
                " VALUES ($1, $2, 'archivist')",
                MEMBERSHIP,
                ORG_B,
            )
    assert error.value.constraint_name == "fk_membership_role_membership"


async def test_updated_at_is_touched(owner: asyncpg.Connection):
    await _seed(owner)
    await owner.execute(
        "UPDATE app.organization SET name = 'Organisation A2', updated_at = '2000-01-01Z'"
        " WHERE id = $1",
        ORG_A,
    )
    assert await owner.fetchval(
        "SELECT updated_at = now() FROM app.organization WHERE id = $1", ORG_A
    )


@pytest.mark.parametrize(
    "role_code", ["central_supervisor", "platform_operator", "guest_contributor"]
)
async def test_membership_role_refuses_roles_of_another_scope(
    owner: asyncpg.Connection, role_code: str
):
    # E1.5a: an organisation membership only holds organisation roles (SECURITY_MODEL §5.1).
    await _seed(owner)
    await _as_org(owner, ORG_A)
    await owner.execute(
        "INSERT INTO app.membership (id, organization_id, user_id) VALUES ($1, $2, $3)",
        MEMBERSHIP,
        ORG_A,
        USER,
    )
    with pytest.raises(asyncpg.ForeignKeyViolationError) as error:
        async with owner.transaction():
            await owner.execute(
                "INSERT INTO app.membership_role (membership_id, organization_id, role_code)"
                " VALUES ($1, $2, $3)",
                MEMBERSHIP,
                ORG_A,
                role_code,
            )
    assert error.value.constraint_name == "fk_membership_role_role_scope"


@pytest.mark.parametrize("role_code", ["org_admin", "author", "visitor", "guest_contributor"])
async def test_platform_role_refuses_roles_of_another_scope(
    owner: asyncpg.Connection, role_code: str
):
    await _seed(owner)
    with pytest.raises(asyncpg.ForeignKeyViolationError) as error:
        async with owner.transaction():
            await owner.execute(
                "INSERT INTO app.platform_role (user_id, role_code) VALUES ($1, $2)",
                USER,
                role_code,
            )
    assert error.value.constraint_name == "fk_platform_role_role_scope"


async def test_platform_role_accepts_platform_roles(owner: asyncpg.Connection):
    await _seed(owner)
    await owner.execute(
        "INSERT INTO app.platform_role (user_id, role_code)"
        " VALUES ($1, 'central_supervisor'), ($1, 'platform_operator')",
        USER,
    )
    scopes = await owner.fetch("SELECT DISTINCT role_scope FROM app.platform_role")
    assert [row["role_scope"] for row in scopes] == ["platform"]
