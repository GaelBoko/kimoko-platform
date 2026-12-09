"""INV-7 — the AI proposes and never validates; a documented fact of AI origin has a source in an
archived page (CLAUDE.md §3; ADR 0030).

Direct SQL (E5.5): constraints and deferred triggers hold for `app_rw` and the owner alike. The
twin tests through the API (`/blocks/{id}/trust`, citations) are in `tests/integration/documents`.
No AI writes before phase 2.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.invariants._archived import ORG_A, SEALED_A, USER_A, connection, draft_page, fails

pytestmark = pytest.mark.docker


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, request.param):
        yield opened


async def _ai_block(conn: asyncpg.Connection, origin: str, status: str) -> asyncpg.Record:
    page = await draft_page(conn)
    block = new_id()
    await conn.execute(
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content,"
        " origin, status) VALUES ($1, $2, $3, 1, 'text', '{}'::jsonb, $4, $5)",
        block, ORG_A, page, origin, status,
    )  # fmt: skip
    return await conn.fetchrow("SELECT id FROM app.block WHERE id = $1", block)  # type: ignore[return-value]


@pytest.mark.parametrize("origin", ["ai", "human_ai"])
async def test_an_ai_documented_fact_needs_an_archived_source(
    conn: asyncpg.Connection, origin: str
):
    await _ai_block(conn, origin, "documented_fact")
    await fails(conn, "documented_fact_requires_archived_source", "SET CONSTRAINTS ALL IMMEDIATE")


async def test_an_archived_source_makes_it_valid_and_removing_it_is_refused(
    conn: asyncpg.Connection,
):
    block = (await _ai_block(conn, "ai", "documented_fact"))["id"]
    source = new_id()
    await conn.execute(
        "INSERT INTO app.source (id, organization_id, source_type_code, reference_text,"
        " archived_page_id, created_by) VALUES ($1, $2, 'testimony', 'Page citée', $3, $4)",
        source, ORG_A, SEALED_A, USER_A,
    )  # fmt: skip
    await conn.execute(
        "INSERT INTO app.block_source (block_id, source_id, organization_id) VALUES ($1, $2, $3)",
        block, source, ORG_A,
    )  # fmt: skip
    await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    await conn.execute("SET CONSTRAINTS ALL DEFERRED")
    await conn.execute("DELETE FROM app.block_source WHERE block_id = $1", block)
    await fails(conn, "documented_fact_requires_archived_source", "SET CONSTRAINTS ALL IMMEDIATE")


async def test_an_ai_block_is_never_validated_without_a_person(conn: asyncpg.Connection):
    block = (await _ai_block(conn, "ai", "hypothesis"))["id"]
    await fails(
        conn, "ck_block_ai_not_self_validated",
        "UPDATE app.block SET validation_level = 'validated', validated_by = NULL WHERE id = $1",
        block,
    )  # fmt: skip
