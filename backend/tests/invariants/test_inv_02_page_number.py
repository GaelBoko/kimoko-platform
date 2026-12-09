"""INV-2 — the number of an archived page never changes and is never reused (CLAUDE.md §3).

Direct SQL (E5.5, DB-22): the number is the one the document's counter just left behind, unique
per document; a withdrawn page keeps its number. Twin tests through the API: E5.4c.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import asyncpg
import pytest

from tests.fixtures.postgres import KimokoPostgres
from tests.invariants._archived import (
    ARCHIVE_A,
    SEALED_A,
    USER_A,
    archive,
    connection,
    draft_page,
    fails,
)

pytestmark = pytest.mark.docker


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, request.param):
        yield opened


async def test_numbers_follow_the_counter_without_gap(conn: asyncpg.Connection):
    assert [await archive(conn, await draft_page(conn, n)) for n in (5, 6, 7)] == [2, 3, 4]


async def test_a_number_ahead_of_or_behind_the_counter_is_refused(conn: asyncpg.Connection):
    page = await draft_page(conn)
    update = (
        "UPDATE app.page SET state = 'archived', number = $2, draft_position = NULL,"
        " sealed_hash = repeat('c', 64), archived_at = now(), archived_by = $3,"
        " archival_file_id = $4 WHERE id = $1"
    )
    # The counter stands at 2 and nothing has been left behind since: 1 is taken, 2 and 3 are ahead.
    await fails(conn, "uq_page_document_number", update, page, 1, USER_A, ARCHIVE_A)
    for number in (2, 3):
        await fails(conn, "page_number_invalid", update, page, number, USER_A, ARCHIVE_A)


async def test_a_number_is_never_reused_even_by_a_withdrawn_page(conn: asyncpg.Connection):
    await conn.execute("UPDATE app.page SET state = 'withdrawn' WHERE id = $1", SEALED_A)
    page = await draft_page(conn)
    assert await archive(conn, page) == 2  # number 1 stays reserved


async def test_the_counter_only_grows_by_one(conn: asyncpg.Connection):
    for sql in (
        "UPDATE app.document SET next_page_number = next_page_number + 2",
        "UPDATE app.document SET next_page_number = next_page_number - 1",
    ):
        await fails(conn, "page_number_invalid", sql)
