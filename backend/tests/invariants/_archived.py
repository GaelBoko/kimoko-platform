"""Shared setup of the invariant tests that need an archived page (SQL, `app_rw` and owner)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Literal
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, USERS, row_id, seed_two_organizations, set_scope

USER_A = USERS[ORG_A]
DOCUMENT_A = row_id("document", ORG_A)
SEALED_A = row_id("sealed_page", ORG_A)  # archived (number 1) and sealed, seeded
ARCHIVE_A = row_id("archive_file", ORG_A)


async def connection(
    pg: KimokoPostgres, role: Literal["app_rw", "owner"]
) -> AsyncIterator[asyncpg.Connection]:
    conn = (
        await owner_connection(pg)
        if role == "owner"
        else await asyncpg.connect(pg.dsn("app_rw", "kimoko_private"))
    )
    transaction = conn.transaction()
    await transaction.start()
    await seed_two_organizations(conn)
    await set_scope(conn, org=ORG_A, user=USER_A)
    yield conn
    await transaction.rollback()
    await conn.close()


async def fails(conn: asyncpg.Connection, message: str, sql: str, *args: object) -> None:
    await conn.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.PostgresError) as raised:
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT s")
    assert message in str(raised.value)


async def draft_page(conn: asyncpg.Connection, position: int = 5) -> UUID:
    page = new_id()
    await conn.execute(
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, $4, $5)",
        page, ORG_A, DOCUMENT_A, position, USER_A,
    )  # fmt: skip
    return page


async def archive(conn: asyncpg.Connection, page: UUID) -> int:
    """Counter first, then the page with the number left behind (DB-22)."""
    taken = await conn.fetchval(
        "UPDATE app.document SET next_page_number = next_page_number + 1 WHERE id = $1"
        " RETURNING next_page_number - 1",
        DOCUMENT_A,
    )
    await conn.execute(
        "UPDATE app.page SET state = 'archived', number = $2, draft_position = NULL,"
        " sealed_hash = repeat('c', 64), archived_at = now(), archived_by = $3,"
        " archival_file_id = $4 WHERE id = $1",
        page, taken, USER_A, ARCHIVE_A,
    )  # fmt: skip
    return int(taken)
