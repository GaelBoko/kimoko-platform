"""`page_text` as `app_rw` (E6.2; DATABASE_DESIGN §14, DB-14).

H-20, INV-1, INV-5. The text belongs to a block of an archived page of its organisation; there is
one current text per block and one row per engine run; a row is never deleted and only
`is_current` changes. Direct SQL on purpose: the recognition service is E6.1.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, ORG_B, USERS, row_id, seed_two_organizations, set_scope

pytestmark = pytest.mark.docker

USER_A = USERS[ORG_A]
PAGE_A = row_id("sealed_page", ORG_A)  # archived, one block with a current text
BLOCK_A = row_id("text_block", ORG_A)
TEXT_A = row_id("page_text", ORG_A)
DRAFT_A = row_id("page", ORG_A)
DRAFT_BLOCK_A = row_id("block", ORG_A)
PAGE_B = row_id("sealed_page", ORG_B)
BLOCK_B = row_id("text_block", ORG_B)

INSERT = (
    "INSERT INTO app.page_text (id, organization_id, page_id, block_id, engine, engine_version,"
    " plain_text, is_current, layout_file_id, quality_score)"
    " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)"
)


@pytest.fixture
async def conn(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    connection = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    transaction = connection.transaction()
    await transaction.start()
    await seed_two_organizations(connection)
    await set_scope(connection, org=ORG_A, user=USER_A)
    yield connection
    await transaction.rollback()
    await connection.close()


async def _fails(conn: asyncpg.Connection, message: str, sql: str, *args: object) -> None:
    await conn.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.PostgresError) as raised:
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT s")
    assert re.search(message, str(raised.value)), str(raised.value)


async def _add(
    conn: asyncpg.Connection,
    *,
    page: UUID = PAGE_A,
    block: UUID = BLOCK_A,
    engine: str = "tesseract-5.4:fra",
    version: str = "1",
    text: str = "Le marché de Brazzaville",
    current: bool = False,
    layout: UUID | None = None,
    quality: float | None = None,
    org: UUID = ORG_A,
) -> UUID:
    row = new_id()
    await conn.execute(
        INSERT, row, org, page, block, engine, version, text, current, layout, quality
    )
    return row


async def test_a_text_of_an_archived_page_is_added_and_found_by_an_unaccented_word(
    conn: asyncpg.Connection,
):
    await conn.execute("UPDATE app.page_text SET is_current = false WHERE id = $1", TEXT_A)
    row = await _add(conn, current=True, quality=0.9)
    found = await conn.fetch(
        "SELECT id FROM app.page_text WHERE is_current"
        " AND search_vector @@ websearch_to_tsquery('app.french_unaccent', 'marche')"
    )
    assert [r["id"] for r in found] == [row]


async def test_only_the_current_text_is_found(conn: asyncpg.Connection):
    await _add(conn, text="Les chevaux du roi", engine="old", current=False)
    assert (
        await conn.fetchval(
            "SELECT count(*) FROM app.page_text WHERE is_current"
            " AND search_vector @@ websearch_to_tsquery('app.french_unaccent', 'cheval')"
        )
        == 0
    )


async def test_a_block_has_one_current_text(conn: asyncpg.Connection):
    await _fails(conn, "uq_page_text_current", INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A,
                 "other", "1", "x", True, None, None)  # fmt: skip


async def test_the_same_run_cannot_be_recorded_twice(conn: asyncpg.Connection):
    await _add(conn, engine="tesseract-5.4:fra", version="1")
    await _fails(conn, "uq_page_text_run", INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A,
                 "tesseract-5.4:fra", "1", "x", False, None, None)  # fmt: skip


async def test_the_new_engine_replaces_the_current_text_in_two_steps(conn: asyncpg.Connection):
    await conn.execute("UPDATE app.page_text SET is_current = false WHERE block_id = $1", BLOCK_A)
    new = await _add(conn, engine="tesseract-5.5:fra", current=True)
    current = await conn.fetch("SELECT id FROM app.page_text WHERE is_current")
    assert [r["id"] for r in current] == [new]
    assert await conn.fetchval("SELECT count(*) FROM app.page_text") == 2  # the old run is kept


async def test_a_draft_page_has_no_recognised_text(conn: asyncpg.Connection):
    await _fails(conn, "page_text_mismatch", INSERT, new_id(), ORG_A, DRAFT_A, DRAFT_BLOCK_A,
                 "probe", "1", "x", True, None, None)  # fmt: skip


async def test_a_block_must_belong_to_the_page(conn: asyncpg.Connection):
    await _fails(conn, "page_text_mismatch", INSERT, new_id(), ORG_A, PAGE_A, DRAFT_BLOCK_A,
                 "probe", "1", "x", False, None, None)  # fmt: skip


async def test_a_text_cannot_point_at_a_page_or_block_of_another_organization(
    conn: asyncpg.Connection,
):
    # The trigger cannot see the rows of B (RLS) and refuses first; the composite
    # keys are the second guard, since foreign key checks do not see RLS.
    await _fails(conn, "page_text_mismatch|fk_page_text", INSERT, new_id(), ORG_A, PAGE_B, BLOCK_B,
                 "probe", "1", "x", False, None, None)  # fmt: skip
    await _fails(conn, "page_text_mismatch|fk_page_text", INSERT, new_id(), ORG_A, PAGE_A, BLOCK_B,
                 "probe", "1", "x", False, None, None)  # fmt: skip


async def test_the_layout_file_must_belong_to_the_organization(conn: asyncpg.Connection):
    other_org_file = row_id("archive_file", ORG_B)
    await _fails(conn, "page_text_mismatch", INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A,
                 "probe", "1", "x", False, other_org_file, None)  # fmt: skip


async def test_the_layout_file_of_the_organization_is_accepted(conn: asyncpg.Connection):
    await _add(conn, engine="layout", layout=row_id("archive_file", ORG_A))


@pytest.mark.parametrize(
    ("column", "value"),
    [("quality_score", "0.2"), ("engine", "'x'"), ("created_at", "now()")],
)
async def test_only_is_current_can_be_updated(conn: asyncpg.Connection, column: str, value: str):
    await _fails(conn, "permission denied", f"UPDATE app.page_text SET {column} = {value}")  # noqa: S608


@pytest.mark.parametrize("sql", ["DELETE FROM app.page_text", "TRUNCATE app.page_text"])
async def test_a_text_is_never_deleted_by_the_application(conn: asyncpg.Connection, sql: str):
    await _fails(conn, "permission denied", sql)


@pytest.mark.parametrize("quality", [-0.1, 1.5])
async def test_the_quality_score_is_between_zero_and_one(conn: asyncpg.Connection, quality: float):
    await _fails(conn, "ck_page_text_quality", INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A,
                 "q", "1", "x", False, None, quality)  # fmt: skip


async def test_an_engine_and_its_version_are_named(conn: asyncpg.Connection):
    await _fails(conn, "ck_page_text_engine", INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A,
                 "", "1", "x", False, None, None)  # fmt: skip


async def test_the_text_of_another_organization_is_not_visible(conn: asyncpg.Connection):
    assert await conn.fetchval("SELECT count(*) FROM app.page_text") == 1
    assert await conn.fetchval("SELECT count(*) FROM app.page_text WHERE page_id = $1", PAGE_B) == 0
