"""The scope items of a publication request in direct SQL (E10.2a; DATABASE_DESIGN §23; INV-3).

`trg_publication_scope_archived`: only archived pages and blocks of archived pages are named.
`trg_publication_scope_draft`: the scope changes only while the request is `draft`. Both answer for
`app_rw` and for the owner; the service refuses first.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import row_id
from tests.invariants._archived import DOCUMENT_A, ORG_A, SEALED_A, USER_A, connection, fails

pytestmark = pytest.mark.docker

DRAFT_PAGE = row_id("page", ORG_A)  # seeded, still a draft
DRAFT_BLOCK = row_id("block", ORG_A)  # its block
ARCHIVED_BLOCK = row_id("text_block", ORG_A)  # the block of the sealed page

ITEM = (
    "INSERT INTO app.publication_scope_item (id, organization_id, request_id, item_type,"
    " document_id, page_id, block_id, excluded) VALUES ($1, $2, $3, $4::app.scope_item_type,"
    " $5, $6, $7, $8)"
)


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, request.param):
        yield opened


async def _request(conn: asyncpg.Connection) -> UUID:
    request_id = new_id()
    await conn.execute(
        "INSERT INTO app.publication_request (id, organization_id, document_id, requested_by,"
        " public_title) VALUES ($1, $2, $3, $4, 'Fictive')",
        request_id,
        ORG_A,
        DOCUMENT_A,
        USER_A,
    )
    return request_id


async def _page_item(
    conn: asyncpg.Connection, request_id: UUID, page: UUID, *, excluded: bool = False
) -> None:
    await conn.execute(ITEM, new_id(), ORG_A, request_id, "page", None, page, None, excluded)


async def _block_item(conn: asyncpg.Connection, request_id: UUID, block: UUID) -> None:
    await conn.execute(ITEM, new_id(), ORG_A, request_id, "block", None, None, block, False)


async def test_an_archived_page_and_a_block_of_an_archived_page_are_accepted(
    conn: asyncpg.Connection,
):
    request_id = await _request(conn)
    await conn.execute(ITEM, new_id(), ORG_A, request_id, "document", DOCUMENT_A, None, None, False)
    await _page_item(conn, request_id, SEALED_A)
    await _block_item(conn, request_id, ARCHIVED_BLOCK)


async def test_a_draft_page_is_refused_named_or_excluded(conn: asyncpg.Connection):
    request_id = await _request(conn)
    for excluded in (False, True):
        await fails(
            conn,
            "scope_not_archived",
            ITEM,
            new_id(),
            ORG_A,
            request_id,
            "page",
            None,
            DRAFT_PAGE,
            None,
            excluded,
        )


async def test_a_block_of_a_draft_page_is_refused(conn: asyncpg.Connection):
    request_id = await _request(conn)
    await fails(
        conn,
        "scope_not_archived",
        ITEM,
        new_id(),
        ORG_A,
        request_id,
        "block",
        None,
        None,
        DRAFT_BLOCK,
        False,
    )


async def test_a_page_archived_later_is_accepted_only_from_then_on(conn: asyncpg.Connection):
    from tests.invariants._archived import archive, draft_page

    request_id = await _request(conn)
    page = await draft_page(conn)
    await fails(
        conn, "scope_not_archived", ITEM,
        new_id(), ORG_A, request_id, "page", None, page, None, False,
    )  # fmt: skip
    await archive(conn, page)
    await _page_item(conn, request_id, page)


async def test_the_scope_of_a_draft_request_is_replaced_by_delete_and_insert(
    conn: asyncpg.Connection,
):
    request_id = await _request(conn)
    await _page_item(conn, request_id, SEALED_A)
    await conn.execute("DELETE FROM app.publication_scope_item WHERE request_id = $1", request_id)
    assert (
        await conn.fetchval(
            "SELECT count(*) FROM app.publication_scope_item WHERE request_id = $1", request_id
        )
        == 0
    )


@pytest.mark.parametrize("state", ["awaiting_authorization", "cancelled", "authorized"])
async def test_the_scope_is_frozen_once_the_request_left_draft(
    conn: asyncpg.Connection, state: str
):
    request_id = await _request(conn)
    await _page_item(conn, request_id, SEALED_A)
    await conn.execute(
        "UPDATE app.publication_request SET state = $2::app.publication_request_state"
        " WHERE id = $1",
        request_id,
        state,
    )
    await fails(
        conn, "publication_scope_frozen", ITEM,
        new_id(), ORG_A, request_id, "page", None, SEALED_A, None, False,
    )  # fmt: skip
    await fails(
        conn,
        "publication_scope_frozen",
        "DELETE FROM app.publication_scope_item WHERE request_id = $1",
        request_id,
    )
