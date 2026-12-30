"""INV-10 — sealing a document is final: no page can be added to it any more (CLAUDE.md §3).

Direct SQL, with `app_rw` and with the owner (E8.1, DB-23, DOM-06): the seal needs no draft and one
archived page; once sealed, no page is inserted (an erratum is a page) and nothing but the internal
visibility changes. Twin through the API (a page, an erratum): end of the file.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.fixtures.archive_api import ArchiveEnv
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import row_id
from tests.fixtures.withdrawals import withdraw_page
from tests.integration.identity.test_me_api import ORG_B, _headers
from tests.invariants._archived import (
    DOCUMENT_A,
    ORG_A,
    SEALED_A,
    USER_A,
    archive,
    connection,
    fails,
)

pytestmark = pytest.mark.docker

SEAL = "UPDATE app.document SET state = 'sealed', sealed_at = now(), sealed_by = $2 WHERE id = $1"


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, request.param):
        yield opened


async def _sealed(conn: asyncpg.Connection) -> None:
    await archive(conn, row_id("page", ORG_A))  # the seeded draft: no draft left
    await conn.execute(SEAL, DOCUMENT_A, USER_A)


async def test_a_document_with_a_draft_is_not_sealed(conn: asyncpg.Connection):
    await fails(conn, "draft_pages_remain", SEAL, DOCUMENT_A, USER_A)


async def test_a_document_without_an_archived_page_is_not_sealed(conn: asyncpg.Connection):
    document = new_id()
    await conn.execute(
        "INSERT INTO app.document (id, organization_id, slug, title, author_id, origin,"
        " created_by) VALUES ($1, $2, 'sans-page', 'Sans page', $3, 'direct', $3)",
        document, ORG_A, USER_A,
    )  # fmt: skip
    await fails(conn, "no_archived_page", SEAL, document, USER_A)


async def test_a_withdrawn_page_counts_as_archived(conn: asyncpg.Connection):
    await archive(conn, row_id("page", ORG_A))
    for page in await conn.fetch("SELECT id FROM app.page WHERE document_id = $1", DOCUMENT_A):
        await withdraw_page(conn, page[0])
    await conn.execute(SEAL, DOCUMENT_A, USER_A)  # R8: a withdrawn page was archived


async def test_no_page_is_added_to_a_sealed_document(conn: asyncpg.Connection):
    await _sealed(conn)
    insert = (
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, 9, $4)"
    )
    await fails(conn, "document_sealed", insert, new_id(), ORG_A, DOCUMENT_A, USER_A)
    erratum = (
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by,"
        " corrects_page_id) VALUES ($1, $2, $3, 9, $4, $5)"
    )  # an erratum is a page: DOM-09
    await fails(conn, "document_sealed", erratum, new_id(), ORG_A, DOCUMENT_A, USER_A, SEALED_A)


async def test_a_sealed_document_only_changes_its_internal_visibility(conn: asyncpg.Connection):
    await _sealed(conn)
    for sql in (
        "UPDATE app.document SET title = 'Autre' WHERE id = $1",
        "UPDATE app.document SET description = 'Autre' WHERE id = $1",
        "UPDATE app.document SET sealed_at = NULL, sealed_by = NULL, state = 'archived'"
        " WHERE id = $1",
        "UPDATE app.document SET sealed_at = now() + interval '1 day' WHERE id = $1",
        "UPDATE app.document SET continues_document_id = NULL, language = 'en' WHERE id = $1",
    ):
        await fails(conn, "document_sealed", sql, DOCUMENT_A)
    await conn.execute(
        "UPDATE app.document SET internal_visibility = 'restricted' WHERE id = $1", DOCUMENT_A
    )  # DB-23


async def test_through_the_api_a_sealed_document_takes_no_page(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, page = await env.seal_one()
    sealed = await env.seal_document(document)
    assert sealed.status_code == 200, sealed.text
    refused = await env.add_page(document)
    assert (refused.status_code, refused.json()["code"]) == (409, "DOCUMENT_SEALED")
    erratum = await env.client.post(
        f"{PREFIX}/pages/{page}/errata",
        json={},
        headers=_headers("sub-ben", ORG_B) | {"Idempotency-Key": str(new_id())},
    )  # an erratum is a page: DOM-09 (E8.2)
    assert (erratum.status_code, erratum.json()["code"]) == (409, "DOCUMENT_SEALED")
    rows = await env.rows(
        "SELECT count(*) AS n FROM app.page WHERE document_id = $1", UUID(document)
    )
    assert rows[0]["n"] == 1
    assert page
