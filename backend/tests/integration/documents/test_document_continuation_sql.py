"""`trg_document_continuation_org` and the loops, in direct SQL (E8.4; DOM-02, DB-23).

The service refuses a loop first; the trigger answers for any other writer, with `app_rw` and with
the owner, and for the sealed document (its link is frozen).
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.invariants._archived import DOCUMENT_A, ORG_A, USER_A, connection, fails

pytestmark = pytest.mark.docker

INSERT = (
    "INSERT INTO app.document (id, organization_id, slug, title, author_id, origin, created_by,"
    " continues_document_id) VALUES ($1, $2, $3, 't', $4, 'direct', $4, $5)"
)
LINK = "UPDATE app.document SET continues_document_id = $2 WHERE id = $1"


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, request.param):
        yield opened


async def _chain(conn: asyncpg.Connection, length: int) -> list[object]:
    """`length` new documents, each continuing the previous one."""
    ids: list[object] = []
    previous = None
    for n in range(length):
        document = new_id()
        await conn.execute(INSERT, document, ORG_A, f"chain-{n}", USER_A, previous)
        ids.append(document)
        previous = document
    return ids


async def test_the_trigger_refuses_a_loop_of_two_and_of_three(conn: asyncpg.Connection):
    first, second, third = await _chain(conn, 3)  # third continues second continues first
    await fails(conn, "continuation_cycle", LINK, first, second)
    await fails(conn, "continuation_cycle", LINK, first, third)
    await conn.execute(LINK, first, DOCUMENT_A)  # a line elsewhere is fine


async def test_a_link_is_walked_only_when_it_changes_and_clearing_is_free(
    conn: asyncpg.Connection,
):
    first, second = await _chain(conn, 2)
    await conn.execute(LINK, second, first)  # same value: no walk, no error
    await conn.execute(LINK, second, None)
    await conn.execute(LINK, first, second)  # now a line the other way round


async def test_a_new_document_cannot_close_a_loop(conn: asyncpg.Connection):
    (only,) = await _chain(conn, 1)
    await conn.execute(INSERT, new_id(), ORG_A, "tail", USER_A, only)
    await fails(
        conn, "continuation_invalid", INSERT, new_id(), ORG_A, "elsewhere", USER_A, new_id()
    )
