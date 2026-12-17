"""INV-7 — the AI proposes and never validates; a documented fact of AI origin has a source in an
archived page (CLAUDE.md §3; ADR 0030).

Direct SQL (E5.5): constraints and deferred triggers hold for `app_rw` and the owner alike. The
twin tests through the API (`/blocks/{id}/trust`, citations) are in `tests/integration/documents`;
the one on a page archived by the real endpoint ends this file (E5.4c).
No AI writes before phase 2.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.archive_api import ArchiveEnv
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_blocks_api import _call
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _page
from tests.integration.documents.test_trust_api import _trust
from tests.integration.identity.test_me_api import ORG_B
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


async def test_through_the_api_an_ai_fact_stands_on_a_page_archived_by_the_endpoint(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    _, archived = await env.seal_one()
    _, draft = await env.complete_page()
    block = (await _page(env.client, draft)).json()["blocks"][0]["id"]
    await _owner_sql(
        env.pg, ORG_B,
        "UPDATE app.block SET origin = 'ai', status = 'hypothesis' WHERE id = $1", UUID(block),
    )  # fmt: skip
    refused = await _trust(env.client, block, status="documented_fact")
    assert refused.json()["code"] == "DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE"
    etag = (await _page(env.client, draft)).headers["ETag"]
    source = {"source_type": "book", "reference_text": "R", "archived_page_id": archived}
    cited = await _call(
        env.client, "POST", f"/blocks/{block}/sources", etag, body={"source": source}
    )
    assert cited.status_code == 201, cited.text
    assert (await _trust(env.client, block, status="documented_fact")).status_code == 200
    # ADR 0030: the last archived source of the fact cannot be removed.
    etag = (await _page(env.client, draft)).headers["ETag"]
    removal = await _call(
        env.client, "DELETE", f"/blocks/{block}/sources/{cited.json()['id']}", etag
    )
    assert (removal.status_code, removal.json()["code"]) == (
        422,
        "DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE",
    )
