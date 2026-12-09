"""INV-1 — an archived page, its blocks and its citations never change (CLAUDE.md §3).

Structural guarantee by direct SQL (E5.5): triggers refuse the change to `app_rw` and to the table
owner alike. The only way out of `archived` is `withdrawn` (H-02). The twin tests through the API
come with the archiving endpoint (E5.4c).
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import asyncpg
import pytest

from tests.fixtures.postgres import KimokoPostgres
from tests.invariants._archived import SEALED_A, connection, fails

pytestmark = pytest.mark.docker


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, request.param):
        yield opened


async def test_an_archived_page_cannot_be_modified_replaced_or_deleted(conn: asyncpg.Connection):
    for sql in (
        "UPDATE app.page SET title = 'autre' WHERE id = $1",
        "UPDATE app.page SET sealed_hash = repeat('f', 64) WHERE id = $1",
        "UPDATE app.page SET number = 2 WHERE id = $1",
        "UPDATE app.page SET state = 'draft', number = NULL, draft_position = 1 WHERE id = $1",
        "DELETE FROM app.page WHERE id = $1",
    ):
        await fails(conn, "page_sealed", sql, SEALED_A)


async def test_the_only_way_out_of_archived_is_withdrawn_and_it_is_final(conn: asyncpg.Connection):
    await conn.execute("UPDATE app.page SET state = 'withdrawn' WHERE id = $1", SEALED_A)
    await fails(
        conn, "page_sealed", "UPDATE app.page SET state = 'archived' WHERE id = $1", SEALED_A
    )
    await fails(conn, "page_sealed", "DELETE FROM app.page WHERE id = $1", SEALED_A)
