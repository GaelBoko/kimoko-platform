"""INV-9, INV-5 — the supervision functions give the platform counts, never a content (E13.5b,
ADR 0094; DATABASE_DESIGN.md §15.3, DB-04, DB-25).

SQL direct, role `app_rw`, inside a transaction rolled back at the end:

- outside the platform scope (organisation or personal scope), both functions refuse to run;
- in the platform scope they count each organisation under its own RLS (the same numbers as a
  transaction of that organisation sees), then hand back the platform scope: right after the
  call, in the same transaction, no tenant row is visible and `app.current_org_id` is empty;
- their signatures carry no text column: an organisation identifier and integers only.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta

import asyncpg
import pytest

from kimoko.core import clock
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, ORG_B, USERS, seed_two_organizations, set_scope

pytestmark = pytest.mark.docker

ANOMALIES = (
    "SELECT * FROM app.platform_anomalies($1)",
    "organization_id, checks_failed, checks_uncertain, reports_open, fixity_failures",
)
METRICS = (
    "SELECT * FROM app.platform_pilot_metrics()",
    "organization_id, archived_pages, active_members",
)


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    transaction = conn.transaction()
    await transaction.start()
    await seed_two_organizations(conn)
    yield conn
    await transaction.rollback()
    await conn.close()


def _since() -> object:
    return clock.now() - timedelta(days=30)


async def _call(conn: asyncpg.Connection, sql: str) -> list[asyncpg.Record]:
    if "$1" in sql:
        return list(await conn.fetch(sql, _since()))
    return list(await conn.fetch(sql))


async def test_the_functions_refuse_to_run_outside_the_platform_scope(app_rw: asyncpg.Connection):
    for scope in ({"org": ORG_A, "user": USERS[ORG_A]}, {"user": USERS[ORG_A], "personal": True}):
        for sql, _ in (ANOMALIES, METRICS):
            await set_scope(app_rw, **scope)  # type: ignore[arg-type]
            with pytest.raises(asyncpg.InsufficientPrivilegeError, match="PLATFORM_SCOPE"):
                async with app_rw.transaction():  # savepoint: the outer transaction goes on
                    await _call(app_rw, sql)


async def test_the_platform_scope_is_restored_in_the_same_transaction(app_rw: asyncpg.Connection):
    for sql, _ in (ANOMALIES, METRICS):
        await set_scope(app_rw, user=USERS[ORG_A], platform=True)
        rows = await _call(app_rw, sql)
        assert {ORG_A, ORG_B} <= {row["organization_id"] for row in rows}
        scope = await app_rw.fetchrow(
            "SELECT current_setting('app.platform_scope', true) AS platform,"
            " current_setting('app.current_org_id', true) AS org, app.current_org() AS current"
        )
        assert tuple(scope) == ("on", "", None)
        # Still the platform context: no content row (DB-04, INV-5).
        assert await app_rw.fetchval("SELECT count(*) FROM app.page") == 0
        assert await app_rw.fetchval("SELECT count(*) FROM app.membership") == 0


async def test_the_counts_are_those_of_each_organisation_under_its_rls(
    app_rw: asyncpg.Connection,
):
    await set_scope(app_rw, user=USERS[ORG_A], platform=True)
    metrics = {row["organization_id"]: row for row in await _call(app_rw, METRICS[0])}
    anomalies = {row["organization_id"]: row for row in await _call(app_rw, ANOMALIES[0])}
    for org in (ORG_A, ORG_B):
        await set_scope(app_rw, org=org, user=USERS[org])
        archived = await app_rw.fetchval("SELECT count(*) FROM app.page WHERE state = 'archived'")
        members = await app_rw.fetchval(
            "SELECT count(*) FROM app.membership m JOIN app.app_user u ON u.id = m.user_id"
            " WHERE m.revoked_at IS NULL AND u.disabled_at IS NULL"
        )
        reports = await app_rw.fetchval(
            "SELECT count(*) FROM app.publication_report WHERE handled_at IS NULL"
        )
        assert (metrics[org]["archived_pages"], metrics[org]["active_members"]) == (
            archived,
            members,
        )
        assert anomalies[org]["reports_open"] == reports
        assert members >= 1


async def test_the_signatures_carry_no_text(app_rw: asyncpg.Connection):
    rows = await app_rw.fetch(
        "SELECT p.proname, p.proargnames, ARRAY(SELECT format_type(t, NULL)"
        " FROM unnest(p.proallargtypes) t) AS types"
        " FROM pg_proc p WHERE p.pronamespace = 'app'::regnamespace"
        " AND p.proname IN ('platform_anomalies', 'platform_pilot_metrics') ORDER BY 1"
    )
    assert [row["proname"] for row in rows] == ["platform_anomalies", "platform_pilot_metrics"]
    expected = {"platform_anomalies": ANOMALIES[1], "platform_pilot_metrics": METRICS[1]}
    for row in rows:
        outputs = [n for n in row["proargnames"] if n != "since"]
        assert ", ".join(outputs) == expected[row["proname"]]
        assert set(row["types"]) <= {"uuid", "bigint", "timestamp with time zone"}, row
