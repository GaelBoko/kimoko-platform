"""Immutability triggers as `app_rw` (E5.5; DATABASE_DESIGN §14; INV-1, INV-2, INV-7, H-22, R8).

A page that is not a draft, its blocks and their citations never change, except the two
transitions (`draft -> archived` with the counter's number, `archived -> withdrawn`) and the
status and validation of a block. A document's state follows its pages. A documented fact of AI
origin keeps an archived source (ADR 0030). Direct SQL: the services come with E5.4b/c.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, USERS, row_id, seed_two_organizations, set_scope

pytestmark = pytest.mark.docker

USER_A = USERS[ORG_A]
DOCUMENT_A = row_id("document", ORG_A)
SEALED_A = row_id("sealed_page", ORG_A)
ARCHIVE_A = row_id("archive_file", ORG_A)
SOURCE_A = row_id("source", ORG_A)
BLOCK_A = row_id("block", ORG_A)  # a human block of the seeded draft page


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
    assert message in str(raised.value)


async def _draft(conn: asyncpg.Connection, position: int, document: UUID = DOCUMENT_A) -> UUID:
    page = new_id()
    await conn.execute(
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, $4, $5)",
        page, ORG_A, document, position, USER_A,
    )  # fmt: skip
    return page


async def _block(conn: asyncpg.Connection, page: UUID, **columns: str) -> UUID:
    block = new_id()
    origin = columns.get("origin", "human")
    status = columns.get("status", "documented_fact")
    await conn.execute(
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content,"
        " origin, status) VALUES ($1, $2, $3, 1, 'text', '{}'::jsonb, $4, $5)",
        block, ORG_A, page, origin, status,
    )  # fmt: skip
    return block


async def _archive(conn: asyncpg.Connection, page: UUID) -> int:
    """The way the service will: the counter first, then the page with the number left behind."""
    document = await conn.fetchval("SELECT document_id FROM app.page WHERE id = $1", page)
    taken = await conn.fetchval(
        "UPDATE app.document SET next_page_number = next_page_number + 1 WHERE id = $1"
        " RETURNING next_page_number - 1",
        document,
    )
    await conn.execute(
        "UPDATE app.page SET state = 'archived', number = $2, draft_position = NULL,"
        " sealed_hash = repeat('c', 64), archived_at = now(), archived_by = $3,"
        " archival_file_id = $4 WHERE id = $1",
        page, taken, USER_A, ARCHIVE_A,
    )  # fmt: skip
    return int(taken)


async def _archived_with_block(
    conn: asyncpg.Connection, *, cited: bool = False
) -> tuple[UUID, UUID]:
    page = await _draft(conn, 5)
    block = await _block(conn, page)
    if cited:
        await conn.execute(
            "INSERT INTO app.block_source (block_id, source_id, organization_id)"
            " VALUES ($1, $2, $3)",
            block, SOURCE_A, ORG_A,
        )  # fmt: skip
    await _archive(conn, page)
    return page, block


# --- pages -------------------------------------------------------------------------------------


async def test_an_archived_page_is_neither_changed_nor_deleted(conn: asyncpg.Connection):
    await _fails(conn, "page_sealed", "UPDATE app.page SET title = 'x' WHERE id = $1", SEALED_A)
    await _fails(conn, "page_sealed", "UPDATE app.page SET number = 9 WHERE id = $1", SEALED_A)
    await _fails(
        conn, "page_sealed",
        "UPDATE app.page SET sealed_hash = repeat('f', 64) WHERE id = $1", SEALED_A,
    )  # fmt: skip
    await _fails(conn, "page_sealed", "DELETE FROM app.page WHERE id = $1", SEALED_A)


async def test_an_archived_page_never_goes_back_to_draft(conn: asyncpg.Connection):
    await _fails(
        conn, "page_sealed",
        "UPDATE app.page SET state = 'draft', number = NULL, draft_position = 3 WHERE id = $1",
        SEALED_A,
    )  # fmt: skip


async def test_a_draft_is_archived_with_the_number_the_counter_left_behind(
    conn: asyncpg.Connection,
):
    page = await _draft(conn, 5)
    assert await _archive(conn, page) == 2  # the seeded sealed page holds number 1
    row = await conn.fetchrow("SELECT state, number FROM app.page WHERE id = $1", page)
    assert row is not None
    assert (row["state"], row["number"]) == ("archived", 2)


async def test_a_number_that_is_not_the_counters_is_refused(conn: asyncpg.Connection):
    page = await _draft(conn, 5)
    update = (
        "UPDATE app.page SET state = 'archived', number = $2, draft_position = NULL,"
        " sealed_hash = repeat('c', 64), archived_at = now(), archived_by = $3,"
        " archival_file_id = $4 WHERE id = $1"
    )
    # The counter was not incremented: the next number is not yet taken (DB-22, INV-2).
    await _fails(conn, "page_number_invalid", update, page, 2, USER_A, ARCHIVE_A)
    await conn.execute("UPDATE app.document SET next_page_number = next_page_number + 1")
    await _fails(conn, "page_number_invalid", update, page, 3, USER_A, ARCHIVE_A)
    await _fails(conn, "page_number_invalid", update, page, 1, USER_A, ARCHIVE_A)


async def test_a_draft_does_not_jump_to_withdrawn(conn: asyncpg.Connection):
    page = await _draft(conn, 5)
    await _fails(conn, "page_sealed", "UPDATE app.page SET state = 'withdrawn' WHERE id = $1", page)


async def test_an_archived_page_can_be_withdrawn_and_nothing_else_after(conn: asyncpg.Connection):
    await _fails(
        conn, "page_sealed",
        "UPDATE app.page SET state = 'withdrawn', title = 'x' WHERE id = $1", SEALED_A,
    )  # fmt: skip
    await conn.execute("UPDATE app.page SET state = 'withdrawn' WHERE id = $1", SEALED_A)
    await _fails(
        conn, "page_sealed", "UPDATE app.page SET state = 'archived' WHERE id = $1", SEALED_A
    )
    await _fails(conn, "page_sealed", "UPDATE app.page SET title = 'x' WHERE id = $1", SEALED_A)
    await _fails(conn, "page_sealed", "DELETE FROM app.page WHERE id = $1", SEALED_A)


async def test_a_draft_still_changes_and_is_deleted(conn: asyncpg.Connection):
    page = await _draft(conn, 5)
    await conn.execute("UPDATE app.page SET title = 'Brouillon' WHERE id = $1", page)
    await conn.execute("DELETE FROM app.page WHERE id = $1", page)


# --- document state ----------------------------------------------------------------------------


async def test_the_document_state_follows_its_pages(conn: asyncpg.Connection):
    state = "SELECT state::text FROM app.document WHERE id = $1"
    assert await conn.fetchval(state, DOCUMENT_A) == "archived"  # the seeded page is archived
    document = new_id()
    await conn.execute(
        "INSERT INTO app.document (id, organization_id, slug, title, author_id, origin,"
        " created_by) VALUES ($1, $2, 'etat', 'État', $3, 'direct', $3)",
        document, ORG_A, USER_A,
    )  # fmt: skip
    page = await _draft(conn, 1, document)
    assert await conn.fetchval(state, document) == "in_construction"
    await _archive(conn, page)
    assert await conn.fetchval(state, document) == "archived"
    await conn.execute("UPDATE app.page SET state = 'withdrawn' WHERE id = $1", page)
    assert await conn.fetchval(state, document) == "archived"  # withdrawn still counts


async def test_a_deleted_draft_leaves_the_state_alone(conn: asyncpg.Connection):
    page = await _draft(conn, 5)
    await conn.execute("DELETE FROM app.page WHERE id = $1", page)
    assert (
        await conn.fetchval("SELECT state::text FROM app.document WHERE id = $1", DOCUMENT_A)
        == "archived"
    )


# --- blocks ------------------------------------------------------------------------------------


async def test_nothing_is_added_under_an_archived_page(conn: asyncpg.Connection):
    await _fails(
        conn, "page_sealed",
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content)"
        " VALUES ($1, $2, $3, 1, 'text', '{}'::jsonb)",
        new_id(), ORG_A, SEALED_A,
    )  # fmt: skip


async def test_an_archived_block_keeps_its_content_and_its_row(conn: asyncpg.Connection):
    _, block = await _archived_with_block(conn)
    for sql in (
        "UPDATE app.block SET text_content = '{\"a\": 1}'::jsonb WHERE id = $1",
        "UPDATE app.block SET text_plain = 'x' WHERE id = $1",
        "UPDATE app.block SET position = 2 WHERE id = $1",
        "UPDATE app.block SET sensitivity = 'sacred' WHERE id = $1",
        "UPDATE app.block SET origin = 'human_ai' WHERE id = $1",
        "DELETE FROM app.block WHERE id = $1",
    ):
        await _fails(conn, "page_sealed", sql, block)


async def test_an_archived_block_cannot_move_to_another_page(conn: asyncpg.Connection):
    _, block = await _archived_with_block(conn)
    draft = await _draft(conn, 6)
    await _fails(
        conn, "page_sealed", "UPDATE app.block SET page_id = $2 WHERE id = $1", block, draft
    )


async def test_a_block_cannot_move_onto_an_archived_page(conn: asyncpg.Connection):
    await _fails(
        conn, "page_sealed", "UPDATE app.block SET page_id = $2 WHERE id = $1", BLOCK_A, SEALED_A
    )


async def test_the_status_and_validation_of_an_archived_block_still_change(
    conn: asyncpg.Connection,
):
    _, block = await _archived_with_block(conn)
    await conn.execute(
        "UPDATE app.block SET status = 'interpretation', validation_level = 'validated',"
        " validated_by = $2, validated_at = now() WHERE id = $1",
        block, USER_A,
    )  # fmt: skip
    row = await conn.fetchrow(
        "SELECT status::text, validation_level::text FROM app.block WHERE id = $1", block
    )
    assert row is not None
    assert (row[0], row[1]) == ("interpretation", "validated")


async def test_blocks_of_a_withdrawn_page_stay_frozen(conn: asyncpg.Connection):
    page, block = await _archived_with_block(conn)
    await conn.execute("UPDATE app.page SET state = 'withdrawn' WHERE id = $1", page)
    await _fails(conn, "page_sealed", "DELETE FROM app.block WHERE id = $1", block)


async def test_a_draft_block_still_changes(conn: asyncpg.Connection):
    await conn.execute("UPDATE app.block SET position = 3, text_plain = 'x' WHERE id = $1", BLOCK_A)


# --- citations ---------------------------------------------------------------------------------


async def test_the_citations_of_an_archived_block_are_frozen(conn: asyncpg.Connection):
    _, block = await _archived_with_block(conn, cited=True)
    other = new_id()
    await conn.execute(
        "INSERT INTO app.source (id, organization_id, source_type_code, reference_text,"
        " created_by) VALUES ($1, $2, 'testimony', 'Autre', $3)",
        other, ORG_A, USER_A,
    )  # fmt: skip
    await _fails(
        conn, "page_sealed",
        "INSERT INTO app.block_source (block_id, source_id, organization_id) VALUES ($1, $2, $3)",
        block, other, ORG_A,
    )  # fmt: skip
    await _fails(conn, "page_sealed", "DELETE FROM app.block_source WHERE block_id = $1", block)
    await _fails(
        conn, "page_sealed",
        "UPDATE app.block_source SET source_id = $2 WHERE block_id = $1", block, other,
    )  # fmt: skip


async def test_the_citations_of_a_draft_block_still_change(conn: asyncpg.Connection):
    await conn.execute("DELETE FROM app.block_source WHERE block_id = $1", BLOCK_A)


# --- INV-7: a documented fact of AI origin keeps an archived source ----------------------------


async def _archived_source(conn: asyncpg.Connection) -> UUID:
    source = new_id()
    await conn.execute(
        "INSERT INTO app.source (id, organization_id, source_type_code, reference_text,"
        " archived_page_id, created_by) VALUES ($1, $2, 'testimony', 'Page citée', $3, $4)",
        source, ORG_A, SEALED_A, USER_A,
    )  # fmt: skip
    return source


async def _cite(conn: asyncpg.Connection, block: UUID, source: UUID) -> None:
    await conn.execute(
        "INSERT INTO app.block_source (block_id, source_id, organization_id) VALUES ($1, $2, $3)",
        block, source, ORG_A,
    )  # fmt: skip


async def test_an_ai_documented_fact_without_archived_source_is_refused(conn: asyncpg.Connection):
    page = await _draft(conn, 5)
    for origin in ("ai", "human_ai"):
        await _block(conn, page, origin=origin)
        await _fails(
            conn, "documented_fact_requires_archived_source", "SET CONSTRAINTS ALL IMMEDIATE"
        )
        await conn.execute("DELETE FROM app.block WHERE page_id = $1", page)


async def test_an_ai_block_that_is_not_a_documented_fact_needs_no_source(
    conn: asyncpg.Connection,
):
    page = await _draft(conn, 5)
    await _block(conn, page, origin="ai", status="hypothesis")
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")


async def test_a_human_documented_fact_needs_no_source(conn: asyncpg.Connection):
    await conn.execute("UPDATE app.block SET status = 'documented_fact' WHERE id = $1", BLOCK_A)
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")


async def test_a_cited_archived_page_makes_the_ai_fact_valid(conn: asyncpg.Connection):
    page = await _draft(conn, 5)
    block = await _block(conn, page, origin="ai")
    await _cite(conn, block, await _archived_source(conn))
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")  # source cited in the same transaction


async def test_a_source_without_archived_page_does_not_count(conn: asyncpg.Connection):
    page = await _draft(conn, 5)
    block = await _block(conn, page, origin="ai")
    await _cite(conn, block, SOURCE_A)  # the seeded source cites no page
    await _fails(conn, "documented_fact_requires_archived_source", "SET CONSTRAINTS ALL IMMEDIATE")


async def test_the_last_citation_of_an_ai_fact_cannot_be_removed(conn: asyncpg.Connection):
    page = await _draft(conn, 5)
    block = await _block(conn, page, origin="ai")
    await _cite(conn, block, await _archived_source(conn))
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    await conn.execute("SET CONSTRAINTS ALL DEFERRED")
    await conn.execute("DELETE FROM app.block_source WHERE block_id = $1", block)
    await _fails(conn, "documented_fact_requires_archived_source", "SET CONSTRAINTS ALL IMMEDIATE")


async def test_the_page_of_a_cited_source_cannot_be_unset(conn: asyncpg.Connection):
    page = await _draft(conn, 5)
    block = await _block(conn, page, origin="ai")
    source = await _archived_source(conn)
    await _cite(conn, block, source)
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    await conn.execute("SET CONSTRAINTS ALL DEFERRED")
    await conn.execute("UPDATE app.source SET archived_page_id = NULL WHERE id = $1", source)
    await _fails(conn, "documented_fact_requires_archived_source", "SET CONSTRAINTS ALL IMMEDIATE")


async def test_the_status_of_a_cited_ai_block_cannot_become_unsourced_fact(
    conn: asyncpg.Connection,
):
    page = await _draft(conn, 5)
    block = await _block(conn, page, origin="ai", status="hypothesis")
    await conn.execute("UPDATE app.block SET status = 'documented_fact' WHERE id = $1", block)
    await _fails(conn, "documented_fact_requires_archived_source", "SET CONSTRAINTS ALL IMMEDIATE")


async def test_deleting_the_block_and_its_citation_is_allowed(conn: asyncpg.Connection):
    page = await _draft(conn, 5)
    block = await _block(conn, page, origin="ai")
    await _cite(conn, block, await _archived_source(conn))
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    await conn.execute("SET CONSTRAINTS ALL DEFERRED")
    await conn.execute("DELETE FROM app.block_source WHERE block_id = $1", block)
    await conn.execute("DELETE FROM app.block WHERE id = $1", block)
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
