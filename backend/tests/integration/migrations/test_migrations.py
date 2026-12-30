"""E0.6 migrations on the real roles and databases (DATABASE_DESIGN.md §20, §22, §23).

The CI cycle `upgrade head -> downgrade base -> upgrade head` runs on both trees; the other tests
check, at head, what each object guarantees, connected as the role that will use it.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core import ids
from tests.fixtures.postgres import KimokoPostgres, alembic

pytestmark = pytest.mark.docker

EXTENSIONS = {"pgcrypto", "unaccent", "pg_trgm", "btree_gist"}
ORG = UUID("0193a1b2-0000-7000-8000-00000000000a")
USER = UUID("0193a1b2-0000-7000-8000-000000000001")
# DB-25: the only SECURITY DEFINER functions (DATABASE_DESIGN.md §15.3, ADR 0094, ADR 0095).
DEFINER_FUNCTIONS = [
    "app.platform_anomalies(timestamp with time zone)",
    "app.platform_pilot_metrics()",
    "app.platform_publication_find(text,text)",
    "app.platform_publication_locate(uuid)",
]


@pytest.fixture(scope="module")
def at_head(kimoko_postgres: KimokoPostgres) -> KimokoPostgres:
    for tree in ("private", "public"):
        alembic(kimoko_postgres, tree, "upgrade", "head")
    return kimoko_postgres


async def _connect(pg: KimokoPostgres, role: str, database: str) -> asyncpg.Connection:
    return await asyncpg.connect(pg.dsn(role, database))


@pytest.fixture
async def private_owner(at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await _connect(at_head, "app_owner", "kimoko_private")
    yield conn
    await conn.close()


@pytest.fixture
async def app_rw(at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await _connect(at_head, "app_rw", "kimoko_private")
    yield conn
    await conn.close()


async def _objects(pg: KimokoPostgres, database: str) -> tuple[set[str], set[str], str | None]:
    conn = await _connect(pg, "app_owner", database)
    try:
        extensions = {r[0] for r in await conn.fetch("SELECT extname FROM pg_extension")}
        schemas = {
            r[0]
            for r in await conn.fetch(
                "SELECT nspname FROM pg_namespace WHERE nspname IN ('app', 'procrastinate', 'pub')"
            )
        }
        version = await conn.fetchval("SELECT version_num FROM public.alembic_version")
        return extensions - {"plpgsql"}, schemas, version
    finally:
        await conn.close()


async def test_up_down_up_on_both_trees(kimoko_postgres: KimokoPostgres):
    pg = kimoko_postgres
    expected = {
        "private": (
            "kimoko_private",
            {"app", "procrastinate"},
            "e13_4a_private_document_export",
        ),
        "public": ("kimoko_public", {"pub"}, "e12_2a_public_incoming_report"),
    }
    for tree, (database, schemas, revision) in expected.items():
        await asyncio.to_thread(alembic, pg, tree, "upgrade", "head")
        assert await _objects(pg, database) == (EXTENSIONS, schemas, revision)
        await asyncio.to_thread(alembic, pg, tree, "downgrade", "base")
        assert await _objects(pg, database) == (set(), set(), None)
        await asyncio.to_thread(alembic, pg, tree, "upgrade", "head")
        assert await _objects(pg, database) == (EXTENSIONS, schemas, revision)


@pytest.mark.parametrize(
    ("database", "config"), [("kimoko_private", "app"), ("kimoko_public", "pub")]
)
async def test_french_search_ignores_accents(at_head: KimokoPostgres, database: str, config: str):
    role = "app_rw" if database == "kimoko_private" else "public_reader"
    conn = await _connect(at_head, role, database)
    try:
        accented, plain, matches = await conn.fetchrow(
            f"SELECT to_tsvector('{config}.french_unaccent', 'Éléphants de la forêt')::text,"
            f" to_tsvector('{config}.french_unaccent', 'ELEPHANTS de la foret')::text,"
            f" to_tsvector('{config}.french_unaccent', 'Éléphants de la forêt')"
            f" @@ websearch_to_tsquery('{config}.french_unaccent', 'éléphant FORET')"
        )
    finally:
        await conn.close()
    # French stemming, stop words removed, accents and case ignored (§17).
    assert accented == plain == "'eleph':1 'foret':4"
    assert matches is True


async def test_tenant_helpers_are_null_until_set_locally(app_rw: asyncpg.Connection):
    query = "SELECT app.current_org(), app.current_app_user()"
    assert tuple(await app_rw.fetchrow(query)) == (None, None)
    async with app_rw.transaction():
        await app_rw.execute(
            "SELECT set_config('app.current_org_id', $1, true),"
            " set_config('app.current_user_id', $2, true)",
            str(ORG),
            str(USER),
        )
        assert tuple(await app_rw.fetchrow(query)) == (ORG, USER)
    # SET LOCAL ends with the transaction; an empty value counts as unset.
    assert tuple(await app_rw.fetchrow(query)) == (None, None)


async def test_touch_updated_at_fires_for_app_rw_without_execute_right(
    private_owner: asyncpg.Connection, app_rw: asyncpg.Connection
):
    from kimoko.core.migrations import touch_updated_at_trigger

    await private_owner.execute(
        "CREATE TABLE app.zz_touch_probe (id int PRIMARY KEY, label text, updated_at timestamptz)"
    )
    try:
        await private_owner.execute(touch_updated_at_trigger("zz_touch_probe"))
        await private_owner.execute(
            "INSERT INTO app.zz_touch_probe VALUES (1, 'a', '2000-01-01T00:00:00Z')"
        )
        await private_owner.execute("GRANT SELECT, UPDATE ON app.zz_touch_probe TO app_rw")
        async with app_rw.transaction():
            await app_rw.execute(
                "UPDATE app.zz_touch_probe SET label = 'b', updated_at = '2001-01-01T00:00:00Z'"
            )
            touched = await app_rw.fetchval(
                "SELECT updated_at = now() FROM app.zz_touch_probe WHERE id = 1"
            )
        assert touched is True
        name = await private_owner.fetchval(
            "SELECT tgname FROM pg_trigger WHERE tgrelid = 'app.zz_touch_probe'::regclass"
        )
        assert name == "trg_z_touch_updated_at"
    finally:
        await private_owner.execute("DROP TABLE app.zz_touch_probe")


async def test_procrastinate_schema_is_installed_for_app_rw_only(private_owner: asyncpg.Connection):
    # E2.3b: Procrastinate's objects, usable by the workers (app_rw), nothing for PUBLIC.
    tables = await private_owner.fetch(
        "SELECT c.oid::regclass::text AS name,"
        " has_table_privilege('app_rw', c.oid, 'SELECT, INSERT, UPDATE, DELETE') AS rw"
        " FROM pg_class c WHERE c.relnamespace = 'procrastinate'::regnamespace AND c.relkind = 'r'"
    )
    assert {r["name"] for r in tables} == {
        "procrastinate.procrastinate_jobs",
        "procrastinate.procrastinate_events",
        "procrastinate.procrastinate_periodic_defers",
        "procrastinate.procrastinate_workers",
    }
    assert all(r["rw"] for r in tables)
    functions = await private_owner.fetch(
        "SELECT p.proname, p.proconfig, has_function_privilege('app_rw', p.oid, 'EXECUTE') AS run"
        " FROM pg_proc p WHERE p.pronamespace = 'procrastinate'::regnamespace"
    )
    assert functions
    for row in functions:
        assert row["proconfig"] == ["search_path=procrastinate, pg_catalog"], row["proname"]
        assert row["run"], row["proname"]
    public_acl = await private_owner.fetchval(
        "SELECT count(*) FROM ("
        " SELECT 1 FROM pg_class c, aclexplode(c.relacl) a"
        " WHERE c.relnamespace = 'procrastinate'::regnamespace AND a.grantee = 0"
        " UNION ALL SELECT 1 FROM pg_proc p, aclexplode(p.proacl) a"
        " WHERE p.pronamespace = 'procrastinate'::regnamespace AND a.grantee = 0) AS granted"
    )
    assert public_acl == 0
    can_create = await private_owner.fetchval(
        "SELECT has_schema_privilege('app_rw', 'procrastinate', 'CREATE')"
    )
    assert can_create is False


async def test_private_rights(private_owner: asyncpg.Connection):
    checks = {
        "app_rw uses app": ("has_schema_privilege('app_rw', 'app', 'USAGE')", True),
        "app_rw cannot create in app": ("has_schema_privilege('app_rw', 'app', 'CREATE')", False),
        "app_rw cannot create in public": (
            "has_schema_privilege('app_rw', 'public', 'CREATE')",
            False,
        ),
        "app_rw uses procrastinate": (
            "has_schema_privilege('app_rw', 'procrastinate', 'USAGE')",
            True,
        ),
        "app_rw calls current_org": (
            "has_function_privilege('app_rw', 'app.current_org()', 'EXECUTE')",
            True,
        ),
        "app_rw cannot call touch_updated_at": (
            "has_function_privilege('app_rw', 'app.touch_updated_at()', 'EXECUTE')",
            False,
        ),
        "app_owner owns app": (
            "(SELECT nspowner::regrole::text FROM pg_namespace WHERE nspname = 'app')"
            " = 'app_owner'",
            True,
        ),
    }
    results = {
        name: await private_owner.fetchval(f"SELECT {sql}") for name, (sql, _) in checks.items()
    }
    assert results == {name: expected for name, (_, expected) in checks.items()}
    # Nothing is granted to PUBLIC on the new schemas and functions.
    public_acl = await private_owner.fetch(
        "SELECT n.nspname FROM pg_namespace n, aclexplode(n.nspacl) a"
        " WHERE n.nspname IN ('app', 'procrastinate') AND a.grantee = 0"
        " UNION ALL SELECT p.proname FROM pg_proc p, aclexplode(p.proacl) a"
        " WHERE p.pronamespace = 'app'::regnamespace AND a.grantee = 0"
    )
    assert public_acl == []
    # DB-25 (E13.5b, E13.5c; ADR 0094, 0095): the supervision and moderation functions are the
    # only SECURITY DEFINER objects of the database, in any schema; each owned by app_owner, with
    # a fixed search_path, nothing for PUBLIC and EXECUTE for app_rw only.
    definers = await private_owner.fetch(
        "SELECT p.oid::regprocedure::text AS signature, p.proowner::regrole::text AS owner,"
        " p.proconfig,"
        " ARRAY(SELECT a.grantee::regrole::text FROM aclexplode(p.proacl) a"
        "       WHERE a.privilege_type = 'EXECUTE' AND a.grantee <> 0"
        "         AND a.grantee <> p.proowner ORDER BY 1) AS executors,"
        " EXISTS (SELECT 1 FROM aclexplode(p.proacl) a WHERE a.grantee = 0) AS public_acl,"
        " p.proacl IS NULL AS default_acl"
        " FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
        " WHERE p.prosecdef AND n.nspname NOT IN ('pg_catalog', 'information_schema')"
        " ORDER BY 1"
    )
    assert [r["signature"] for r in definers] == DEFINER_FUNCTIONS
    for row in definers:
        assert row["owner"] == "app_owner", row["signature"]
        assert row["proconfig"] == ["search_path=pg_catalog, pg_temp"], row["signature"]
        assert row["default_acl"] is False, row["signature"]  # NULL ACL = EXECUTE for PUBLIC
        assert row["public_acl"] is False, row["signature"]
        assert row["executors"] == ["app_rw"], row["signature"]


async def test_public_default_rights(at_head: KimokoPostgres):
    owner = await _connect(at_head, "app_owner", "kimoko_public")
    reader = await _connect(at_head, "public_reader", "kimoko_public")
    writer = await _connect(at_head, "publisher_writer", "kimoko_public")
    try:
        await owner.execute("CREATE TABLE pub.zz_probe (id int PRIMARY KEY)")
        await writer.execute("INSERT INTO pub.zz_probe VALUES (1)")
        assert await reader.fetchval("SELECT count(*) FROM pub.zz_probe") == 1
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await reader.execute("INSERT INTO pub.zz_probe VALUES (2)")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await reader.execute("CREATE TABLE pub.zz_other (id int)")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await writer.execute("CREATE TABLE pub.zz_other (id int)")
    finally:
        await owner.execute("DROP TABLE IF EXISTS pub.zz_probe")
        for conn in (owner, reader, writer):
            await conn.close()


async def test_incoming_report_is_write_only_for_the_public_api(at_head: KimokoPostgres):
    """ARCH-07 (E12.2a, ADR 0086): `public_reader` inserts a report and can never read it again;
    `publisher_writer` reads and deletes it, nothing else."""
    reader = await _connect(at_head, "public_reader", "kimoko_public")
    writer = await _connect(at_head, "publisher_writer", "kimoko_public")
    report_id = ids.new_id()
    try:
        await reader.execute(
            "INSERT INTO pub.incoming_report (id, publication_id, reason) VALUES ($1, $2, 'error')",
            report_id,
            ids.new_id(),
        )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await reader.fetchval("SELECT count(*) FROM pub.incoming_report")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await reader.execute("DELETE FROM pub.incoming_report WHERE id = $1", report_id)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await writer.execute(
                "UPDATE pub.incoming_report SET reason = 'other' WHERE id = $1", report_id
            )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await writer.execute(
                "INSERT INTO pub.incoming_report (id, publication_id, reason)"
                " VALUES ($1, $2, 'error')",
                ids.new_id(),
                ids.new_id(),
            )
        assert await writer.fetchval("SELECT count(*) FROM pub.incoming_report") == 1
        assert await writer.execute("DELETE FROM pub.incoming_report WHERE id = $1", report_id) == (
            "DELETE 1"
        )
    finally:
        for conn in (reader, writer):
            await conn.close()


async def test_publication_report_rights_of_app_rw(private_owner: asyncpg.Connection):
    """E12.2a: read and insert; update only the handling columns (SEC-16); no delete."""
    table = "app.publication_report"
    rights = {
        name: await private_owner.fetchval(
            "SELECT has_table_privilege('app_rw', $1, $2)", table, name
        )
        for name in ("SELECT", "INSERT", "DELETE", "TRUNCATE")
    }
    assert rights == {"SELECT": True, "INSERT": True, "DELETE": False, "TRUNCATE": False}
    columns = {
        row["attname"]: row["ok"]
        for row in await private_owner.fetch(
            "SELECT attname, has_column_privilege('app_rw', $1, attname, 'UPDATE') AS ok"
            " FROM pg_attribute WHERE attrelid = $1::regclass AND attnum > 0 AND NOT attisdropped",
            table,
        )
    }
    assert {c for c, ok in columns.items() if ok} == {
        "handled_by",
        "handled_at",
        "resolution",
        "reporter_contact_enc",
    }
    rls = await private_owner.fetchrow(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = $1::regclass", table
    )
    assert tuple(rls) == (True, True)
