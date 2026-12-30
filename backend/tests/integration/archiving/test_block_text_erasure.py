"""The text of the blocks of a withdrawn page whose key is erased is emptied, nothing else
(E12.4c, option 2 of ADR 0091, decision of Gael of 28/12/2026; INV-1, H-02, DB-15).

Direct SQL, as `app_rw` and as the owner of the tables: `trg_a_block_immutable` lets
`text_plain` and `caption` go to NULL and `text_content` to the empty document only on a
`withdrawn` page whose `page_key.wrapped_dek` is NULL. Before the erasure, on an archived page, or
for any other column or value, it stays `page_sealed`. The seal is never touched.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Literal
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.withdrawals import withdraw_page
from tests.invariants._archived import ARCHIVE_A, DOCUMENT_A, ORG_A, USER_A, connection, fails

pytestmark = pytest.mark.docker

CANARY = f"canari-e124c-texte-saisi-{new_id().hex[-12:]}"
EMPTY = '{"type": "doc", "content": []}'
ERASE = (  # what `documents.repositories.blocks.erase_texts_of_page` writes
    "UPDATE app.block SET text_plain = NULL, caption = NULL,"
    ' text_content = \'{"type": "doc", "content": []}\'::jsonb WHERE page_id = $1'
)
SHRED = (
    "UPDATE app.page_key SET wrapped_dek = NULL, shredded_at = now(), shredded_by = $2"
    " WHERE page_id = $1"
)
TYPED = (
    '{"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "'
    + CANARY
    + '"}]}]}'
)
BLOCK = "SELECT text_content::text, text_plain, caption FROM app.block WHERE page_id = $1"
DUMP = "SELECT row_to_json(b)::text FROM app.block b WHERE page_id = $1"


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    role: Literal["app_rw", "owner"] = request.param
    async for opened in connection(kimoko_postgres_at_head, role):
        yield opened


async def _typed(conn: asyncpg.Connection) -> UUID:
    """An archived page of A with a key and one text block that carries the canary, archived the
    way the service does (counter first, then the page with the number left behind)."""
    page = new_id()
    await conn.execute(
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, 17, $4)",
        page, ORG_A, DOCUMENT_A, USER_A,
    )  # fmt: skip
    await conn.execute(
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content,"
        " text_plain, caption) VALUES ($1, $2, $3, 1, 'text', $4::jsonb, $5, $5)",
        new_id(), ORG_A, page, TYPED, CANARY,
    )  # fmt: skip
    number = await conn.fetchval(
        "UPDATE app.document SET next_page_number = next_page_number + 1 WHERE id = $1"
        " RETURNING next_page_number - 1",
        DOCUMENT_A,
    )
    await conn.execute(
        "UPDATE app.page SET state = 'archived', number = $2, draft_position = NULL,"
        " sealed_hash = repeat('c', 64), archived_at = now(), archived_by = $3,"
        " archival_file_id = $4 WHERE id = $1",
        page, number, USER_A, ARCHIVE_A,
    )  # fmt: skip
    await conn.execute(
        "INSERT INTO app.page_key (page_id, organization_id, kek_ref, wrapped_dek)"
        " VALUES ($1, $2, 'local/keys/x:v1', '\\x01')",
        page, ORG_A,
    )  # fmt: skip
    return page


async def test_the_text_of_the_blocks_goes_only_once_the_key_is_erased(conn: asyncpg.Connection):
    page = await _typed(conn)
    page_row = (
        "SELECT state::text, number, sealed_hash, archival_file_id FROM app.page WHERE id = $1"
    )
    number, sealed_hash = (await conn.fetchrow(page_row, page))[1:3]

    await fails(conn, "page_sealed", ERASE, page)  # archived
    await withdraw_page(conn, page, crypto_shred=True)
    await fails(conn, "page_sealed", ERASE, page)  # withdrawn, key alive
    assert CANARY in "".join(r[0] for r in await conn.fetch(DUMP, page))
    await conn.execute(SHRED, page, USER_A)
    await conn.execute(ERASE, page)

    ((content, plain, caption),) = await conn.fetch(BLOCK, page)
    assert (content, plain, caption) == (EMPTY, None, None)
    assert CANARY not in "".join(r[0] for r in await conn.fetch(DUMP, page))  # canary
    # INV-1: the page, its number and its fingerprint are what they were.
    row = await conn.fetchrow(page_row, page)
    assert (row[0], row[1], row[2]) == ("withdrawn", number, sealed_hash)


async def test_a_withdrawal_without_erasure_keeps_the_text(conn: asyncpg.Connection):
    page = await _typed(conn)
    await withdraw_page(conn, page, crypto_shred=False)
    await fails(conn, "page_sealed", ERASE, page)
    await fails(conn, "page_key_shred_refused", SHRED, page, USER_A)
    await fails(conn, "page_sealed", ERASE, page)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE app.block SET text_plain = 'autre' WHERE page_id = $1",
        "UPDATE app.block SET caption = 'autre' WHERE page_id = $1",
        'UPDATE app.block SET text_content = \'{"type": "doc"}\'::jsonb WHERE page_id = $1',
        "UPDATE app.block SET language = 'en' WHERE page_id = $1",
        "UPDATE app.block SET position = 9 WHERE page_id = $1",
        "UPDATE app.block SET sensitivity = 'sacred' WHERE page_id = $1",
        "UPDATE app.block SET origin = 'ai' WHERE page_id = $1",
        "UPDATE app.block SET text_plain = NULL, language = 'en' WHERE page_id = $1",
        "DELETE FROM app.block WHERE page_id = $1",
    ],
)
async def test_after_the_erasure_every_other_change_stays_refused(
    conn: asyncpg.Connection, sql: str
):
    page = await _typed(conn)
    await withdraw_page(conn, page, crypto_shred=True)
    await conn.execute(SHRED, page, USER_A)
    await fails(conn, "page_sealed", sql, page)


async def test_nothing_is_added_under_an_erased_page(conn: asyncpg.Connection):
    page = await _typed(conn)
    await withdraw_page(conn, page, crypto_shred=True)
    await conn.execute(SHRED, page, USER_A)
    await fails(
        conn, "page_sealed",
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content)"
        " VALUES ($1, $2, $3, 2, 'text', '{}'::jsonb)",
        new_id(), ORG_A, page,
    )  # fmt: skip
