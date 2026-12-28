"""`public_representation.block_id` (E11.3a, migration `e11_3a`, ADR 0070, H-23) in direct SQL.

NULL for the files of a whole page; a block of the same organisation for the media of a block;
never a block of another organisation (composite foreign key), for `app_rw` and the owner.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres, alembic
from tests.fixtures.tenants import ORG_B, row_id
from tests.invariants._archived import ORG_A, connection, fails

pytestmark = pytest.mark.docker

PUBLICATION_PAGE_A = row_id("publication_page", ORG_A)  # seeded
BLOCK_A = row_id("block", ORG_A)
BLOCK_B = row_id("block", ORG_B)
HASH = "c" * 64
REPRESENTATION = (
    "INSERT INTO app.public_representation (id, organization_id, publication_page_id, kind,"
    " public_object_key, sha256, format, cleaning_policy_version, block_id)"
    " VALUES ($1, $2, $3, 'thumbnail', 'key', $4, 'image/webp', 1, $5)"
)


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, request.param):
        yield opened


async def test_a_file_of_the_whole_page_has_no_block(conn: asyncpg.Connection):
    await conn.execute(REPRESENTATION, new_id(), ORG_A, PUBLICATION_PAGE_A, HASH, None)


async def test_a_file_of_a_block_of_the_organisation_is_accepted(conn: asyncpg.Connection):
    await conn.execute(REPRESENTATION, new_id(), ORG_A, PUBLICATION_PAGE_A, HASH, BLOCK_A)
    stored = await conn.fetchval(
        "SELECT count(*) FROM app.public_representation WHERE block_id = $1", BLOCK_A
    )
    assert stored >= 1


async def test_a_block_of_another_organisation_is_refused(conn: asyncpg.Connection):
    await fails(
        conn,
        "fk_public_representation_block",
        REPRESENTATION,
        new_id(),
        ORG_A,
        PUBLICATION_PAGE_A,
        HASH,
        BLOCK_B,
    )


async def test_an_unknown_block_is_refused(conn: asyncpg.Connection):
    await fails(
        conn,
        "fk_public_representation_block",
        REPRESENTATION,
        new_id(),
        ORG_A,
        PUBLICATION_PAGE_A,
        HASH,
        new_id(),
    )


async def test_the_block_column_is_indexed(conn: asyncpg.Connection):
    definition = await conn.fetchval(
        "SELECT indexdef FROM pg_indexes WHERE schemaname = 'app'"
        " AND indexname = 'ix_public_representation_block'"
    )
    assert definition is not None
    assert "(block_id, organization_id)" in definition
    assert "WHERE (block_id IS NOT NULL)" in definition


async def test_app_rw_cannot_change_the_block_of_a_file(
    kimoko_postgres_at_head: KimokoPostgres,
):
    async for app_rw in connection(kimoko_postgres_at_head, "app_rw"):
        await fails(
            app_rw,
            "permission denied",
            "UPDATE app.public_representation SET block_id = NULL WHERE block_id IS NOT NULL",
        )


async def test_the_migration_goes_down_and_up_again(
    kimoko_postgres_at_head: KimokoPostgres,
):
    pg = kimoko_postgres_at_head
    # The revision before E11.3a by name: later migrations stack on top of it.
    await asyncio.to_thread(alembic, pg, "private", "downgrade", "e11_2a_private_publisher")
    owner = await asyncpg.connect(pg.dsn("app_owner", "kimoko_private"))
    try:
        column = (
            "SELECT count(*) FROM information_schema.columns WHERE table_schema = 'app'"
            " AND table_name = 'public_representation' AND column_name = 'block_id'"
        )
        assert await owner.fetchval(column) == 0
        await asyncio.to_thread(alembic, pg, "private", "upgrade", "head")
        assert await owner.fetchval(column) == 1
    finally:
        await owner.close()
