"""Documents, pages and blocks in construction, as `app_rw` (E4.1a; DATABASE_DESIGN §8, §14).

Each case runs in a transaction holding two organisations (one document, page and block each)
that is rolled back. Composite keys keep every row inside its organisation; the triggers answer
with stable codes (`P0001`).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, ORG_B, USERS, row_id, seed_two_organizations, set_scope
from tests.invariants._archived import archive

pytestmark = pytest.mark.docker

DOC_A = row_id("document", ORG_A)
PAGE_A = row_id("page", ORG_A)
DOC_B = row_id("document", ORG_B)
USER_A = USERS[ORG_A]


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
    with pytest.raises((asyncpg.RaiseError, asyncpg.PostgresError)) as raised:
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT s")
    assert message in str(raised.value)


async def _page(conn: asyncpg.Connection, doc: UUID, position: int, **extra: object) -> UUID:
    page_id = new_id()
    await conn.execute(
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, $4, $5)",
        page_id,
        ORG_A,
        doc,
        position,
        USER_A,
    )
    return page_id


# --- document ------------------------------------------------------------------------


async def test_a_document_slug_and_title_are_checked(conn: asyncpg.Connection):
    insert = (
        "INSERT INTO app.document (id, organization_id, slug, title, author_id, origin,"
        " created_by) VALUES ($1, $2, $3, $4, $5, 'direct', $5)"
    )
    await _fails(conn, "ck_document_slug", insert, new_id(), ORG_A, "Bad Slug", "t", USER_A)
    await _fails(conn, "ck_document_title", insert, new_id(), ORG_A, "good-slug", "", USER_A)
    await _fails(conn, "uq_document_org_slug", insert, new_id(), ORG_A, "rls-check", "t", USER_A)
    await conn.execute(insert, new_id(), ORG_A, "good-slug", "t", USER_A)


async def test_a_continuation_stays_in_the_organisation(conn: asyncpg.Connection):
    await _fails(
        conn,
        "continuation_invalid",
        "UPDATE app.document SET continues_document_id = $1 WHERE id = $2",
        DOC_B,
        DOC_A,
    )
    await _fails(
        conn,
        "ck_document_not_self_continuation",
        "UPDATE app.document SET continues_document_id = id WHERE id = $1",
        DOC_A,
    )


async def test_the_page_counter_only_grows_by_one(conn: asyncpg.Connection):
    await conn.execute("UPDATE app.document SET next_page_number = 2 WHERE id = $1", DOC_A)
    for value in (4, 1):
        await _fails(
            conn,
            "page_number_invalid",
            "UPDATE app.document SET next_page_number = $1 WHERE id = $2",
            value,
            DOC_A,
        )


async def test_a_sealed_document_takes_no_new_page(conn: asyncpg.Connection):
    # E8.1: no draft left (the seeded one is archived) and an archived page already there (DOM-06).
    await archive(conn, PAGE_A)
    await _fails(
        conn,
        "ck_document_sealed",
        "UPDATE app.document SET sealed_at = now(), sealed_by = $2 WHERE id = $1",
        DOC_A,
        USER_A,
    )  # state must say `sealed` too: the derived state is the archiving epic's job (E5, R8)
    await conn.execute(
        "UPDATE app.document SET state = 'sealed', sealed_at = now(), sealed_by = $2 WHERE id = $1",
        DOC_A,
        USER_A,
    )
    await _fails(
        conn,
        "document_sealed",
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, 9, $4)",
        new_id(),
        ORG_A,
        DOC_A,
        USER_A,
    )


# --- document_member -----------------------------------------------------------------


async def test_only_guest_contributors_are_members_of_a_document(conn: asyncpg.Connection):
    sql = (
        "INSERT INTO app.document_member (document_id, organization_id, user_id, role_code,"
        " invited_by) VALUES ($1, $2, $3, $4, $3)"
    )
    other = new_id()
    await conn.execute(
        "INSERT INTO app.app_user (id, keycloak_sub, display_name, email)"
        " VALUES ($1, 'sub-x', 'X', 'x@example.org')",
        other,
    )
    await _fails(conn, "ck_document_member_role", sql, DOC_A, ORG_A, other, "author")
    await _fails(conn, "fk_document_member_document", sql, DOC_B, ORG_A, other, "guest_contributor")
    await conn.execute(sql, DOC_A, ORG_A, other, "guest_contributor")


# --- page ----------------------------------------------------------------------------


async def test_a_new_page_is_a_draft_without_number(conn: asyncpg.Connection):
    insert = (
        "INSERT INTO app.page (id, organization_id, document_id, state, number, draft_position,"
        " created_by{extra}) VALUES ($1, $2, $3, $4, $5, $6, $7{values})"
    )
    plain = insert.format(extra="", values="")
    await _fails(conn, "page_insert_invalid", plain, new_id(), ORG_A, DOC_A, "draft", 3, 2, USER_A)
    # An archived page is not insertable at all (E5 archives a draft).
    await _fails(
        conn, "page_insert_invalid", plain, new_id(), ORG_A, DOC_A, "archived", None, None, USER_A
    )
    await _fails(conn, "fk_page_document", plain, new_id(), ORG_A, DOC_B, "draft", None, 2, USER_A)


async def test_draft_positions_are_unique_and_dates_coherent(conn: asyncpg.Connection):
    await _page(conn, DOC_A, 2)
    await _fails(
        conn,
        "uq_page_document_draft_position",
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, 2, $4)",
        new_id(),
        ORG_A,
        DOC_A,
        USER_A,
    )
    await _fails(
        conn,
        "ck_page_dates",
        "UPDATE app.page SET date_precision = 'day', page_date_start = '2020-02-01',"
        " page_date_end = '2020-01-01' WHERE id = $1",
        PAGE_A,
    )
    await _fails(
        conn,
        "ck_page_undated",
        "UPDATE app.page SET page_date_start = '2020-01-01' WHERE id = $1",
        PAGE_A,
    )


async def test_an_erratum_corrects_an_archived_page_of_the_same_document(
    conn: asyncpg.Connection,
):
    await _fails(
        conn,
        "erratum_target_invalid",
        "UPDATE app.page SET corrects_page_id = $2 WHERE id = $1",
        PAGE_A,
        await _page(conn, DOC_A, 5),  # a draft is not correctable
    )


# --- block ---------------------------------------------------------------------------


async def _file(conn: asyncpg.Connection, scan_state: str, org: UUID = ORG_A) -> UUID:
    file_id = new_id()
    await conn.execute(
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, scan_state) VALUES ($1, $2, 'working', $3, 'block_file',"
        " 'image/png', 3, repeat('a', 64), CAST($4 AS app.scan_state))",
        file_id,
        org,
        f"{org}/{file_id}",
        scan_state,
    )
    return file_id


_BLOCK = (
    "INSERT INTO app.block (id, organization_id, page_id, position, type, file_id)"
    " VALUES ($1, $2, $3, $4, 'image', $5)"
)


async def test_a_block_carries_only_a_clean_file_of_its_organisation(conn: asyncpg.Connection):
    await _fails(
        conn, "file_not_clean", _BLOCK, new_id(), ORG_A, PAGE_A, 2, await _file(conn, "pending")
    )
    await _fails(
        conn, "file_not_clean", _BLOCK, new_id(), ORG_A, PAGE_A, 2, await _file(conn, "infected")
    )
    await conn.execute(_BLOCK, new_id(), ORG_A, PAGE_A, 2, await _file(conn, "clean"))


async def test_block_shape_positions_and_trust_are_checked(conn: asyncpg.Connection):
    clean = await _file(conn, "clean")
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")  # deferred by default
    await _fails(conn, "uq_block_page_position", _BLOCK, new_id(), ORG_A, PAGE_A, 1, clean)
    await _fails(
        conn,
        "ck_block_text",
        "INSERT INTO app.block (id, organization_id, page_id, position, type)"
        " VALUES ($1, $2, $3, 2, 'text')",
        new_id(),
        ORG_A,
        PAGE_A,
    )
    await _fails(
        conn,
        "ck_block_file",
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content)"
        " VALUES ($1, $2, $3, 2, 'image', '{}')",
        new_id(),
        ORG_A,
        PAGE_A,
    )
    block = row_id("block", ORG_A)
    await _fails(
        conn,
        "ck_block_validated_fields",
        "UPDATE app.block SET validation_level = 'validated' WHERE id = $1",
        block,
    )
    await _fails(
        conn,
        "ck_block_ai_not_self_validated",
        "UPDATE app.block SET origin = 'ai', validation_level = 'validated', validated_by = NULL"
        " WHERE id = $1",
        block,
    )
    await _fails(
        conn,
        "ck_block_sacred_request",
        "UPDATE app.block SET sacred_archive_requested = true WHERE id = $1",
        block,
    )


async def test_positions_may_be_swapped_inside_a_transaction(conn: asyncpg.Connection):
    second = new_id()
    await conn.execute(
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content)"
        " VALUES ($1, $2, $3, 2, 'text', '{}')",
        second,
        ORG_A,
        PAGE_A,
    )
    first = row_id("block", ORG_A)
    # DEFERRABLE INITIALLY DEFERRED: the swap is checked at commit, not row by row.
    await conn.execute("UPDATE app.block SET position = 2 WHERE id = $1", first)
    await conn.execute("UPDATE app.block SET position = 1 WHERE id = $1", second)
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")


async def test_a_block_cannot_point_at_a_page_of_another_organisation(conn: asyncpg.Connection):
    await _fails(
        conn,
        "fk_block_page",
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content)"
        " VALUES ($1, $2, $3, 3, 'text', '{}')",
        new_id(),
        ORG_A,
        row_id("page", ORG_B),
    )


async def test_updated_at_is_touched_by_a_trigger(conn: asyncpg.Connection):
    names = await conn.fetch(
        "SELECT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid"
        " WHERE t.tgname = 'trg_z_touch_updated_at'"
    )
    assert {"document", "page", "block"} <= {row["relname"] for row in names}


async def test_rows_follow_the_organisation_scope(conn: asyncpg.Connection):
    # The draft and the sealed page of the shared seeders (E5.4a), none of organisation B.
    assert await conn.fetchval("SELECT count(*) FROM app.page") == 2
    await set_scope(conn, org=ORG_B, user=USERS[ORG_B])
    assert await conn.fetchval("SELECT count(*) FROM app.page WHERE id = $1", PAGE_A) == 0
