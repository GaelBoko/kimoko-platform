"""INV-5, INV-9 — the moderation functions locate a publication in force, never a content
(E13.5c, ADR 0095; API-11; DATABASE_DESIGN.md §15.3, DB-04, DB-25).

SQL direct, role `app_rw`, inside a transaction rolled back at the end:

- outside the platform scope (organisation or personal scope), both functions refuse to run;
- in the platform scope they find the publication of its organisation, under its RLS, then hand
  back the platform scope: right after the call, no tenant row is visible and
  `app.current_org_id` is empty;
- a publication neither `published` nor `suspended`, an unknown identifier or slug: no row;
- their outputs are an identifier, an organisation and a state: no text, no document.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import asyncpg
import pytest

from kimoko.core import ids
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import (
    ORG_A,
    ORG_B,
    USERS,
    row_id,
    seed_two_organizations,
    set_scope,
)

pytestmark = pytest.mark.docker

LOCATE = "SELECT * FROM app.platform_publication_locate($1)"
FIND = "SELECT * FROM app.platform_publication_find($1, $2)"


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    transaction = conn.transaction()
    await transaction.start()
    await seed_two_organizations(conn)
    yield conn
    await transaction.rollback()
    await conn.close()


async def _scope_is_platform(conn: asyncpg.Connection) -> None:
    scope = await conn.fetchrow(
        "SELECT current_setting('app.platform_scope', true) AS platform,"
        " current_setting('app.current_org_id', true) AS org, app.current_org() AS current"
    )
    assert tuple(scope) == ("on", "", None)
    assert await conn.fetchval("SELECT count(*) FROM app.publication") == 0
    assert await conn.fetchval("SELECT count(*) FROM app.document") == 0


async def test_the_functions_refuse_to_run_outside_the_platform_scope(app_rw: asyncpg.Connection):
    publication = row_id("publication", ORG_B)
    calls = ((LOCATE, (publication,)), (FIND, ("rls-b", "fictive")))
    for scope in ({"org": ORG_B, "user": USERS[ORG_B]}, {"user": USERS[ORG_B], "personal": True}):
        for sql, args in calls:
            await set_scope(app_rw, **scope)  # type: ignore[arg-type]
            with pytest.raises(asyncpg.InsufficientPrivilegeError, match="PLATFORM_SCOPE"):
                async with app_rw.transaction():  # savepoint: the outer transaction goes on
                    await app_rw.fetch(sql, *args)


async def test_the_publication_is_found_in_its_organisation_and_the_scope_restored(
    app_rw: asyncpg.Connection,
):
    for org in (ORG_A, ORG_B):
        publication = row_id("publication", org)
        slug = "rls-a" if org == ORG_A else "rls-b"
        for sql, args in ((LOCATE, (publication,)), (FIND, (slug, "fictive"))):
            await set_scope(app_rw, user=USERS[org], platform=True)
            rows = await app_rw.fetch(sql, *args)
            assert [tuple(r) for r in rows] == [(publication, org, "published")], sql
            await _scope_is_platform(app_rw)


async def test_nothing_is_found_for_an_unknown_or_ended_publication(app_rw: asyncpg.Connection):
    await set_scope(app_rw, user=USERS[ORG_A], platform=True)
    assert await app_rw.fetch(LOCATE, ids.new_id()) == []
    assert await app_rw.fetch(FIND, "rls-a", "unknown") == []
    assert await app_rw.fetch(FIND, "no-such-org", "fictive") == []
    await _scope_is_platform(app_rw)
    # Organisation B withdraws its publication: no longer in force, no longer found.
    await set_scope(app_rw, org=ORG_B, user=USERS[ORG_B])
    publication = row_id("publication", ORG_B)
    await app_rw.execute(
        "UPDATE app.publication SET state = 'withdrawn', ended_at = now() WHERE id = $1",
        publication,
    )
    await set_scope(app_rw, user=USERS[ORG_B], platform=True)
    assert await app_rw.fetch(LOCATE, publication) == []
    assert await app_rw.fetch(FIND, "rls-b", "fictive") == []
    await _scope_is_platform(app_rw)


async def test_the_signatures_carry_no_text_out(app_rw: asyncpg.Connection):
    rows = await app_rw.fetch(
        "SELECT p.proname, p.proargnames, p.proargmodes::text[] AS modes,"
        " ARRAY(SELECT format_type(t, NULL) FROM unnest(p.proallargtypes) t) AS types"
        " FROM pg_proc p WHERE p.pronamespace = 'app'::regnamespace"
        " AND p.proname LIKE 'platform_publication_%' ORDER BY 1"
    )
    assert [row["proname"] for row in rows] == [
        "platform_publication_find",
        "platform_publication_locate",
    ]
    for row in rows:
        outputs = [
            (name, kind.removeprefix("app."))
            for name, kind, mode in zip(row["proargnames"], row["types"], row["modes"], strict=True)
            if mode == "t"
        ]
        assert outputs == [
            ("publication_id", "uuid"),
            ("organization_id", "uuid"),
            ("state", "publication_state"),
        ], row["proname"]
