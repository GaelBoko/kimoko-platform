"""`document_export` as `app_rw` and as owner (E13.4a; DATABASE_DESIGN §10; API-06, INV-5).

Six states, three of them terminal; the request never changes, a ready package never changes, one
export in progress per document and requester, the requester alone sees the row, and no row is
ever deleted. Direct SQL on purpose. The tenant seeder adds one `requested` export per organisation.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, USERS, row_id, seed_two_organizations, set_scope

pytestmark = pytest.mark.docker

USER_A = USERS[ORG_A]
DOCUMENT_A = row_id("document", ORG_A)
FILE_A = row_id("file_object", ORG_A)
EXPORT_A = row_id("document_export", ORG_A)
READY = (
    "UPDATE app.document_export SET state = 'ready', file_id = $2,"
    " package_sha256 = repeat('c', 64), size_bytes = 10, ready_at = now(),"
    " expires_at = now() + interval '7 days' WHERE id = $1"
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


async def _state(conn: asyncpg.Connection, state: str, **extra: str) -> None:
    sets = ", ".join([f"state = '{state}'", *(f"{k} = {v}" for k, v in extra.items())])
    await conn.execute(f"UPDATE app.document_export SET {sets} WHERE id = $1", EXPORT_A)  # noqa: S608


async def test_the_happy_path_then_a_terminal_state(conn: asyncpg.Connection):
    await _state(conn, "building")
    await conn.execute(READY, EXPORT_A, FILE_A)
    await _fails(
        conn, "export_immutable",
        "UPDATE app.document_export SET package_sha256 = repeat('d', 64) WHERE id = $1", EXPORT_A,
    )  # fmt: skip
    await _state(conn, "revoked", ended_at="now()")
    await _fails(conn, "export_immutable", "UPDATE app.document_export SET state = 'expired',"
                 " ended_at = now() WHERE id = $1", EXPORT_A)  # fmt: skip


async def test_no_state_is_skipped(conn: asyncpg.Connection):
    await _fails(conn, "export_transition_invalid", READY, EXPORT_A, FILE_A)
    await _state(conn, "failed", error_code="'EXPORT_INTEGRITY_FAILED'", ended_at="now()")
    await _fails(conn, "export_immutable", "UPDATE app.document_export SET state = 'building',"
                 " error_code = NULL, ended_at = NULL WHERE id = $1", EXPORT_A)  # fmt: skip


async def test_the_request_never_changes(conn: asyncpg.Connection):
    await _fails(
        conn, "permission denied",
        "UPDATE app.document_export SET requested_by = requested_by WHERE id = $1", EXPORT_A,
    )  # fmt: skip


async def test_one_export_in_progress_per_document_and_requester(conn: asyncpg.Connection):
    insert = (
        "INSERT INTO app.document_export (id, organization_id, document_id, requested_by)"
        " VALUES ($1, $2, $3, $4)"
    )
    await _fails(
        conn, "uq_document_export_in_progress", insert, new_id(), ORG_A, DOCUMENT_A, USER_A
    )
    await _state(conn, "failed", error_code="'EXPORT_TOO_LARGE'", ended_at="now()")
    await conn.execute(insert, new_id(), ORG_A, DOCUMENT_A, USER_A)


async def test_another_member_does_not_see_the_export(conn: asyncpg.Connection):
    other = new_id()
    await conn.execute(
        "INSERT INTO app.app_user (id, keycloak_sub, display_name, email)"
        " VALUES ($1, $2, 'Autre membre fictif', $3)",
        other, f"sub-{other}", f"{other}@example.org",
    )  # fmt: skip
    await set_scope(conn, org=ORG_A, user=other)
    assert await conn.fetchval("SELECT count(*) FROM app.document_export") == 0
    assert (
        await conn.execute(
            "UPDATE app.document_export SET state = 'building' WHERE id = $1", EXPORT_A
        )
        == "UPDATE 0"
    )


@pytest.mark.parametrize(
    "statement", ["DELETE FROM app.document_export", "TRUNCATE app.document_export"]
)
async def test_an_export_is_never_deleted(owner: asyncpg.Connection, statement: str):
    await _fails(owner, "export_immutable", statement)
