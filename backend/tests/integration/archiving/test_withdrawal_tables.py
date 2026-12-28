"""`page_withdrawal` as `app_rw` and as owner (E12.4a; DATABASE_DESIGN §10; H-02, INV-1, INV-5).

A request names an archived page of its organisation; its texts never change, each approval and
its closing are written once, and no row is ever deleted. Direct SQL on purpose.
The tenant seeder (`tests/fixtures/tenants.py`) adds one request on the sealed page of each
organisation.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, ORG_B, USERS, row_id, seed_two_organizations, set_scope

pytestmark = pytest.mark.docker

USER_A = USERS[ORG_A]
DRAFT_A = row_id("page", ORG_A)
SEALED_A = row_id("sealed_page", ORG_A)
WITHDRAWAL_A = row_id("page_withdrawal", ORG_A)
WITHDRAWAL_B = row_id("page_withdrawal", ORG_B)

INSERT = (
    "INSERT INTO app.page_withdrawal (id, organization_id, page_id, reason_code, reason_text,"
    " public_notice, crypto_shred, requested_by)"
    " VALUES ($1, $2, $3, $4, 'motif du retrait', 'mention publique', $5, $6)"
)


async def _connection(pg: KimokoPostgres, role: str) -> AsyncIterator[asyncpg.Connection]:
    connection = (
        await owner_connection(pg)
        if role == "owner"
        else await asyncpg.connect(pg.dsn("app_rw", "kimoko_private"))
    )
    transaction = connection.transaction()
    await transaction.start()
    await seed_two_organizations(connection)
    await set_scope(connection, org=ORG_A, user=USER_A)
    yield connection
    await transaction.rollback()
    await connection.close()


@pytest.fixture
async def conn(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    async for connection in _connection(kimoko_postgres_at_head, "app_rw"):
        yield connection


@pytest.fixture
async def owner(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    async for connection in _connection(kimoko_postgres_at_head, "owner"):
        yield connection


async def _fails(conn: asyncpg.Connection, message: str, sql: str, *args: object) -> None:
    await conn.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.PostgresError) as raised:
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT s")
    assert message in str(raised.value)


async def test_a_draft_page_cannot_be_withdrawn(conn: asyncpg.Connection):
    await _fails(
        conn, "page_not_archived", INSERT, new_id(), ORG_A, DRAFT_A, "personal_data", False, USER_A
    )


async def test_one_open_request_per_page(conn: asyncpg.Connection):
    await _fails(
        conn,
        "uq_page_withdrawal_open",
        INSERT, new_id(), ORG_A, SEALED_A, "personal_data", False, USER_A,
    )  # fmt: skip
    await conn.execute(
        "UPDATE app.page_withdrawal SET cancelled_at = now() WHERE id = $1", WITHDRAWAL_A
    )
    await conn.execute(INSERT, new_id(), ORG_A, SEALED_A, "personal_data", False, USER_A)


async def test_sacred_knowledge_is_never_crypto_shredded(conn: asyncpg.Connection):
    await conn.execute(
        "UPDATE app.page_withdrawal SET cancelled_at = now() WHERE id = $1", WITHDRAWAL_A
    )
    await _fails(
        conn,
        "ck_withdrawal_shred_reason",
        INSERT, new_id(), ORG_A, SEALED_A, "sacred_knowledge", True, USER_A,
    )  # fmt: skip


async def test_an_approval_is_written_once(conn: asyncpg.Connection):
    approve = (
        "UPDATE app.page_withdrawal SET approved_by_admin = $2, approved_by_admin_at = now()"
        " WHERE id = $1"
    )
    await conn.execute(approve, WITHDRAWAL_A, USER_A)
    await _fails(conn, "withdrawal_immutable", approve, WITHDRAWAL_A, new_id())


async def test_a_closed_request_never_changes_again(conn: asyncpg.Connection):
    await conn.execute(
        "UPDATE app.page_withdrawal SET cancelled_at = now() WHERE id = $1", WITHDRAWAL_A
    )
    await _fails(
        conn,
        "withdrawal_immutable",
        "UPDATE app.page_withdrawal SET approved_by_admin = $2, approved_by_admin_at = now()"
        " WHERE id = $1",
        WITHDRAWAL_A,
        USER_A,
    )


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE app.page_withdrawal SET reason_text = 'autre motif'",
        "UPDATE app.page_withdrawal SET public_notice = 'autre mention'",
        "UPDATE app.page_withdrawal SET page_id = page_id",
        "DELETE FROM app.page_withdrawal",
        "TRUNCATE app.page_withdrawal",
    ],
)
async def test_app_rw_changes_neither_the_texts_nor_deletes(conn: asyncpg.Connection, sql: str):
    await _fails(conn, "permission denied", sql)


@pytest.mark.parametrize(
    ("sql", "message"),
    [
        ("UPDATE app.page_withdrawal SET reason_text = 'autre motif'", "withdrawal_immutable"),
        ("DELETE FROM app.page_withdrawal", "withdrawal_immutable"),
        ("TRUNCATE app.page_withdrawal", "withdrawal_immutable"),
    ],
)
async def test_the_owner_cannot_either(owner: asyncpg.Connection, sql: str, message: str):
    await _fails(owner, message, sql)


async def test_a_request_of_another_organization_is_not_visible(conn: asyncpg.Connection):
    assert await conn.fetchval("SELECT array_agg(id) FROM app.page_withdrawal") == [WITHDRAWAL_A]
    assert (
        await conn.fetchval("SELECT count(*) FROM app.page_withdrawal WHERE id = $1", WITHDRAWAL_B)
        == 0
    )
