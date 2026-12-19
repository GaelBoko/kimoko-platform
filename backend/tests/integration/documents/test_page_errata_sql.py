"""Errata in direct SQL, with `app_rw` and with the owner (E8.2; R3, DOM-03, INV-5, INV-9).

`trg_page_erratum_target` refuses an erratum of a draft or of a page of another document;
`v_page_errata` (DATABASE_DESIGN.md §15.2) only shows archived errata, under the RLS of `page`.
The erratum of a sealed document is in `tests/invariants/test_inv_10_document_sealed.py`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_B, USERS, set_scope
from tests.invariants._archived import (
    DOCUMENT_A,
    ORG_A,
    SEALED_A,
    USER_A,
    archive,
    connection,
    draft_page,
    fails,
)

pytestmark = pytest.mark.docker

ERRATUM = (
    "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by,"
    " corrects_page_id) VALUES ($1, $2, $3, $4, $5, $6)"
)
VIEW = "SELECT page_id, erratum_page_id, erratum_number FROM app.v_page_errata"


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, request.param):
        yield opened


async def test_the_view_shows_an_erratum_once_archived(conn: asyncpg.Connection):
    erratum = new_id()
    await conn.execute(ERRATUM, erratum, ORG_A, DOCUMENT_A, 9, USER_A, SEALED_A)
    assert await conn.fetch(VIEW) == []  # in construction: never shown (INV-9)

    number = await archive(conn, erratum)

    rows = [tuple(r) for r in await conn.fetch(VIEW)]
    assert rows == [(SEALED_A, erratum, number)]
    await set_scope(conn, org=ORG_B, user=USERS[ORG_B])
    assert await conn.fetch(VIEW) == []  # INV-5: the RLS of `page` (forced) applies to the reader


async def test_an_erratum_corrects_an_archived_page_of_the_same_document(
    conn: asyncpg.Connection,
):
    draft = await draft_page(conn)
    await fails(
        conn, "erratum_target_invalid", ERRATUM, new_id(), ORG_A, DOCUMENT_A, 9, USER_A, draft
    )
    other: UUID = new_id()
    await conn.execute(
        "INSERT INTO app.document (id, organization_id, slug, title, author_id, origin,"
        " created_by) VALUES ($1, $2, 'autre-fonds', 'Autre', $3, 'direct', $3)",
        other, ORG_A, USER_A,
    )  # fmt: skip
    await fails(
        conn, "erratum_target_invalid", ERRATUM, new_id(), ORG_A, other, 1, USER_A, SEALED_A
    )


async def test_the_view_is_read_only_for_app_rw(kimoko_postgres_at_head: KimokoPostgres):
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    try:
        privileges = await conn.fetchval(
            "SELECT string_agg(privilege_type, ',' ORDER BY privilege_type)"
            " FROM information_schema.role_table_grants"
            " WHERE table_schema = 'app' AND table_name = 'v_page_errata' AND grantee = 'app_rw'"
        )
        options = await conn.fetchval(
            "SELECT reloptions::text FROM pg_class WHERE oid = 'app.v_page_errata'::regclass"
        )
    finally:
        await conn.close()
    assert privileges == "SELECT"
    assert options == "{security_invoker=true}"
