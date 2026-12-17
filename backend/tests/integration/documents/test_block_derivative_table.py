"""`app.block_derivative`: the thumbnail and light copy of a block of an archived page (E6.3a).

Run with the role of the application (`app_rw`), on two organisations: the rules are the database's
(trigger, composite keys, rights, RLS), not only the service's.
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

PAGE_A = row_id("sealed_page", ORG_A)  # archived, one block with a thumbnail
BLOCK_A = row_id("text_block", ORG_A)
FILE_A = row_id("derivative_file", ORG_A)
DRAFT_A = row_id("page", ORG_A)
DRAFT_BLOCK_A = row_id("block", ORG_A)
PAGE_B = row_id("sealed_page", ORG_B)
BLOCK_B = row_id("text_block", ORG_B)

INSERT = (
    "INSERT INTO app.block_derivative (id, organization_id, page_id, block_id, kind, file_id,"
    " source_sha256, engine, engine_version) VALUES ($1, $2, $3, $4, $5, $6, repeat('a', 64),"
    " $7, $8)"
)


@pytest.fixture
async def conn(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    connection = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    transaction = connection.transaction()
    await transaction.start()
    await seed_two_organizations(connection)
    await set_scope(connection, org=ORG_A, user=USERS[ORG_A])
    yield connection
    await transaction.rollback()
    await connection.close()


async def _fails(conn: asyncpg.Connection, message: str, sql: str, *args: object) -> None:
    await conn.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.PostgresError) as raised:
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT s")
    assert re.search(message, str(raised.value)), str(raised.value)


async def _file(conn: asyncpg.Connection, role: str, bucket: str = "derivatives") -> UUID:
    file_id = new_id()
    await conn.execute(
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, scan_state) VALUES ($1, $2, $3::app.storage_bucket, $4,"
        " $5::app.file_role, 'image/webp', 3, repeat('c', 64), 'clean')",
        file_id,
        ORG_A,
        bucket,
        f"{ORG_A}/{file_id}",
        role,
    )
    return file_id


async def test_a_derivative_of_a_block_of_an_archived_page_is_added(conn: asyncpg.Connection):
    light = await _file(conn, "light_copy")
    await conn.execute(INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A, "light_copy", light, "pillow", "1")
    kinds = await conn.fetch("SELECT kind FROM app.block_derivative ORDER BY kind")
    assert [r["kind"] for r in kinds] == ["light_copy", "thumbnail"]


async def test_the_same_run_cannot_be_recorded_twice(conn: asyncpg.Connection):
    again = await _file(conn, "thumbnail")
    await _fails(conn, "uq_block_derivative_run", INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A,
                 "thumbnail", again, "pillow", "1")  # fmt: skip


async def test_a_later_engine_adds_a_row(conn: asyncpg.Connection):
    newer = await _file(conn, "thumbnail")
    await conn.execute(INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A, "thumbnail", newer, "pillow", "2")
    assert await conn.fetchval("SELECT count(*) FROM app.block_derivative") == 2


async def test_a_draft_page_has_no_derivative(conn: asyncpg.Connection):
    await _fails(conn, "block_derivative_mismatch", INSERT, new_id(), ORG_A, DRAFT_A,
                 DRAFT_BLOCK_A, "thumbnail", FILE_A, "pillow", "1")  # fmt: skip


async def test_a_block_must_belong_to_the_page(conn: asyncpg.Connection):
    await _fails(conn, "block_derivative_mismatch", INSERT, new_id(), ORG_A, PAGE_A,
                 DRAFT_BLOCK_A, "thumbnail", FILE_A, "pillow", "2")  # fmt: skip


async def test_the_file_must_have_the_role_of_the_kind(conn: asyncpg.Connection):
    wrong = await _file(conn, "light_copy")
    await _fails(conn, "block_derivative_mismatch", INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A,
                 "thumbnail", wrong, "pillow", "2")  # fmt: skip


async def test_the_file_must_be_in_the_bucket_of_the_derivatives(conn: asyncpg.Connection):
    working = await _file(conn, "thumbnail", bucket="working")
    await _fails(conn, "block_derivative_mismatch", INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A,
                 "thumbnail", working, "pillow", "2")  # fmt: skip


async def test_a_derivative_cannot_point_at_a_page_block_or_file_of_another_organization(
    conn: asyncpg.Connection,
):
    # The trigger cannot see the rows of B (RLS) and refuses first; the composite keys are the
    # second guard, since foreign key checks do not see RLS.
    other = "block_derivative_mismatch|fk_block_derivative"
    await _fails(conn, other, INSERT, new_id(), ORG_A, PAGE_B, BLOCK_B, "thumbnail", FILE_A,
                 "probe", "1")  # fmt: skip
    await _fails(conn, other, INSERT, new_id(), ORG_A, PAGE_A, BLOCK_B, "thumbnail", FILE_A,
                 "probe", "1")  # fmt: skip
    await _fails(conn, other, INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A, "thumbnail",
                 row_id("derivative_file", ORG_B), "probe", "1")  # fmt: skip


async def test_a_kind_is_one_of_two(conn: asyncpg.Connection):
    await _fails(conn, "ck_block_derivative_kind", INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A,
                 "poster", FILE_A, "pillow", "9")  # fmt: skip


async def test_an_engine_and_its_version_are_named(conn: asyncpg.Connection):
    await _fails(conn, "ck_block_derivative_engine", INSERT, new_id(), ORG_A, PAGE_A, BLOCK_A,
                 "thumbnail", FILE_A, "", "1")  # fmt: skip


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE app.block_derivative SET engine = 'x'",
        "DELETE FROM app.block_derivative",
        "TRUNCATE app.block_derivative",
    ],
)
async def test_a_derivative_is_never_changed_or_deleted_by_the_application(
    conn: asyncpg.Connection, sql: str
):
    await _fails(conn, "permission denied", sql)


async def test_the_derivatives_of_another_organization_are_not_visible(conn: asyncpg.Connection):
    assert await conn.fetchval("SELECT count(*) FROM app.block_derivative") == 1
    assert (
        await conn.fetchval("SELECT count(*) FROM app.block_derivative WHERE page_id = $1", PAGE_B)
        == 0
    )
