"""INV-6 — every business operation is written to an append-only journal chained by hashes
(CLAUDE.md §3; DATABASE_DESIGN.md §13.1, §14).

Structural guarantee, by direct SQL (E2.1a):

- `app_rw` holds SELECT and INSERT only: UPDATE, DELETE and TRUNCATE are refused by privileges;
- the trigger `trg_a_append_only` refuses them to every role, the table owner included;
- the shape of a chain is pinned by constraints (chain of the organisation, first entry, unique
  `seq`);
- the `platform` chain is reachable in the platform context only (DB-04), and an organisation
  never sees it.

The application guarantee (`AuditLog.append` in the same transaction, gap-free `seq` under
concurrency) is tested with `core.audit` (E2.1b); chain verification with `verify_chain` (E2.2).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, ORG_B, USERS, row_id, seed_two_organizations, set_scope

pytestmark = pytest.mark.docker

ZERO = "0" * 64
PLATFORM_ENTRY = UUID("0193a1b2-0000-7000-8000-0000000006a1")
OTHER_ENTRY = UUID("0193a1b2-0000-7000-8000-0000000006a2")

INSERT = (
    "INSERT INTO app.audit_log (id, chain_id, seq, occurred_at, organization_id, actor_id,"
    " actor_system, operation, object_type, object_id, prev_hash, entry_hash)"
    " VALUES ($1, $2, $3, now(), $4, $5, $6, 'ROLE_GRANTED', 'membership', NULL, $7, $8)"
)


async def _connect(pg: KimokoPostgres, role: str) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(pg.dsn(role, "kimoko_private"))
    transaction = conn.transaction()
    await transaction.start()
    await seed_two_organizations(conn)
    yield conn
    await transaction.rollback()
    await conn.close()


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    async for conn in _connect(kimoko_postgres_at_head, "app_rw"):
        yield conn


@pytest.fixture
async def owner(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    async for conn in _connect(kimoko_postgres_at_head, "app_owner"):
        yield conn


# --- Privileges ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE app.audit_log SET details = '{\"x\": 1}'::jsonb",
        "UPDATE app.audit_log SET entry_hash = repeat('b', 64)",
        "DELETE FROM app.audit_log",
        "TRUNCATE app.audit_log",
    ],
)
async def test_app_rw_cannot_update_delete_or_truncate(app_rw: asyncpg.Connection, statement: str):
    await set_scope(app_rw, org=ORG_A, user=USERS[ORG_A])
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with app_rw.transaction():
            await app_rw.execute(statement)
    count = await app_rw.fetchval("SELECT count(*) FROM app.audit_log")
    assert count == 1


async def test_app_rw_privileges_are_select_and_insert_only(app_rw: asyncpg.Connection):
    rights = await app_rw.fetchrow(
        "SELECT has_table_privilege('app.audit_log', 'SELECT') AS s,"
        " has_table_privilege('app.audit_log', 'INSERT') AS i,"
        " has_table_privilege('app.audit_log', 'UPDATE') AS u,"
        " has_table_privilege('app.audit_log', 'DELETE') AS d,"
        " has_table_privilege('app.audit_log', 'TRUNCATE') AS t"
    )
    assert tuple(rights) == (True, True, False, False, False)


# --- Trigger: even the owner cannot rewrite the journal --------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE app.audit_log SET entry_hash = repeat('b', 64)",
        "UPDATE app.audit_log SET details = details",
        "DELETE FROM app.audit_log",
        "TRUNCATE app.audit_log",
    ],
)
async def test_trigger_refuses_the_owner(owner: asyncpg.Connection, statement: str):
    await set_scope(owner, org=ORG_A)  # FORCE RLS: the owner needs a scope to reach the row
    assert await owner.fetchval("SELECT count(*) FROM app.audit_log") == 1
    with pytest.raises(asyncpg.RaiseError, match=r"^append_only$"):
        async with owner.transaction():
            await owner.execute(statement)
    entry = await owner.fetchrow("SELECT entry_hash, details FROM app.audit_log")
    assert entry["entry_hash"] == "a" * 64


async def test_trigger_names_follow_db_24(owner: asyncpg.Connection):
    rows = await owner.fetch(
        "SELECT tgname FROM pg_trigger WHERE tgrelid = 'app.audit_log'::regclass"
        " AND NOT tgisinternal ORDER BY tgname"
    )
    assert [row[0] for row in rows] == ["trg_a_append_only", "trg_a_append_only_truncate"]


# --- Shape of a chain ------------------------------------------------------------------------


async def test_next_entry_of_a_chain_is_accepted(app_rw: asyncpg.Connection):
    await set_scope(app_rw, org=ORG_A, user=USERS[ORG_A])
    await app_rw.execute(
        INSERT, OTHER_ENTRY, f"org:{ORG_A}", 2, ORG_A, USERS[ORG_A], None, "a" * 64, "c" * 64
    )
    assert await app_rw.fetchval("SELECT max(seq) FROM app.audit_log") == 2


@pytest.mark.parametrize(
    ("chain", "seq", "prev_hash", "entry_hash", "actor_system"),
    [
        (f"org:{ORG_B}", 2, "a" * 64, "c" * 64, None),  # chain of another organisation
        ("platform", 2, "a" * 64, "c" * 64, None),  # platform chain with an organisation
        (f"org:{ORG_A}", 1, "a" * 64, "c" * 64, None),  # duplicate seq
        (f"org:{ORG_A}", 0, ZERO, "c" * 64, None),  # seq starts at 1
        (f"org:{ORG_A}", 2, ZERO, "c" * 64, None),  # only the first entry follows zeros
        (f"org:{ORG_A}", 2, "A" * 64, "c" * 64, None),  # lowercase hexadecimal
        (f"org:{ORG_A}", 2, "a" * 64, "c" * 63, None),  # 64 characters
        (f"org:{ORG_A}", 2, "a" * 64, "c" * 64, "publisher"),  # `system:<name>`
    ],
)
async def test_malformed_entries_are_refused(
    app_rw: asyncpg.Connection,
    chain: str,
    seq: int,
    prev_hash: str,
    entry_hash: str,
    actor_system: str | None,
):
    await set_scope(app_rw, org=ORG_A, user=USERS[ORG_A])
    with pytest.raises((asyncpg.CheckViolationError, asyncpg.UniqueViolationError)):
        async with app_rw.transaction():
            await app_rw.execute(
                INSERT, OTHER_ENTRY, chain, seq, ORG_A, USERS[ORG_A], actor_system,
                prev_hash, entry_hash,
            )  # fmt: skip


async def test_an_entry_names_an_actor(app_rw: asyncpg.Connection):
    await set_scope(app_rw, org=ORG_A)
    with pytest.raises(asyncpg.CheckViolationError):
        async with app_rw.transaction():
            await app_rw.execute(
                INSERT, OTHER_ENTRY, f"org:{ORG_A}", 2, ORG_A, None, None, "a" * 64, "c" * 64
            )
    await app_rw.execute(
        INSERT, OTHER_ENTRY, f"org:{ORG_A}", 2, ORG_A, None, "system:publisher", "a" * 64, "c" * 64
    )


# --- Platform chain (DB-04) ------------------------------------------------------------------


async def test_platform_chain_lives_in_the_platform_context_only(app_rw: asyncpg.Connection):
    await set_scope(app_rw, user=USERS[ORG_A], platform=True)
    await app_rw.execute(
        INSERT, PLATFORM_ENTRY, "platform", 1, None, USERS[ORG_A], None, ZERO, "d" * 64
    )
    rows = await app_rw.fetch("SELECT id, organization_id FROM app.audit_log")
    assert [tuple(row) for row in rows] == [(PLATFORM_ENTRY, None)]  # no organisation's entry

    await set_scope(app_rw, org=ORG_A, user=USERS[ORG_A])
    ids = {row[0] for row in await app_rw.fetch("SELECT id FROM app.audit_log")}
    assert ids == {row_id("audit_log", ORG_A)}  # neither B's chain nor the platform's

    for scope in ({"org": ORG_A}, {"user": USERS[ORG_A], "personal": True}, {}):
        await set_scope(app_rw, **scope)  # type: ignore[arg-type]
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            async with app_rw.transaction():
                await app_rw.execute(
                    INSERT, OTHER_ENTRY, "platform", 2, None, USERS[ORG_A], None,
                    "d" * 64, "e" * 64,
                )  # fmt: skip
