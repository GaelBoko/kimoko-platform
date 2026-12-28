"""The publisher's private tables in direct SQL (E11.2a; DATABASE_DESIGN §12, §15; ADR 0067).

`trg_publication_page_number` (R6): a published page is an archived page of the publication's
document, under its own number. Constraints, DB-18, the narrow rights of `app_rw` (end of life
only, never `DELETE`) and the append-only history (R17), for `app_rw` and the owner. The RLS of
the four tables is covered by `tests/security/test_rls_tenant_tables.py` (seeders in
`tests/fixtures/tenants.py`).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_B, row_id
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

PUBLICATION_A = row_id("publication", ORG_A)  # seeded: published, slug `fictive`
PUBLICATION_PAGE_A = row_id("publication_page", ORG_A)  # seeded: SEALED_A, number 1
REPRESENTATION_A = row_id("public_representation", ORG_A)
HISTORY_A = row_id("publication_history", ORG_A)
HASH = "a" * 64
ENDED_AT = datetime(2026, 12, 23, 10, tzinfo=UTC)  # fixed clock

PUBLICATION = (
    "INSERT INTO app.publication (id, organization_id, request_id, document_id, public_slug,"
    " state, published_at, download_terms, ended_at)"
    " VALUES ($1, $2, $3, $4, $5, $6::app.publication_state, now(), $7, $8)"
)
PAGE = (
    "INSERT INTO app.publication_page (id, organization_id, publication_id, source_page_id,"
    " public_number, included_block_ids, is_full_page, public_sha256, published_at)"
    " VALUES ($1, $2, $3, $4, $5, $6::uuid[], $7, $8, now())"
)
REPRESENTATION = (
    "INSERT INTO app.public_representation (id, organization_id, publication_page_id, kind,"
    " public_object_key, sha256, format, cleaning_policy_version)"
    " VALUES ($1, $2, $3, $4, 'key', $5, 'pdf', $6)"
)
HISTORY = (
    "INSERT INTO app.publication_history (id, organization_id, publication_id, event)"
    " VALUES ($1, $2, $3, $4)"
)


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, request.param):
        yield opened


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, "app_rw"):
        yield opened


async def _request(conn: asyncpg.Connection, document: UUID = DOCUMENT_A) -> UUID:
    request_id = new_id()
    await conn.execute(
        "INSERT INTO app.publication_request (id, organization_id, document_id, requested_by,"
        " public_title) VALUES ($1, $2, $3, $4, 'Fictive')",
        request_id, ORG_A, document, USER_A,
    )  # fmt: skip
    return request_id


async def _publication(
    conn: asyncpg.Connection,
    slug: str = "other",
    *,
    state: str = "published",
    ended: bool = False,
    document: UUID = DOCUMENT_A,
) -> UUID:
    publication = new_id()
    ended_at = ENDED_AT if ended else None
    await conn.execute(
        PUBLICATION,
        publication, ORG_A, await _request(conn, document), document, slug, state,
        "view_only", ended_at,
    )  # fmt: skip
    return publication


async def _other_document_archived_page(conn: asyncpg.Connection) -> tuple[UUID, UUID]:
    """A second document of A with one archived page (number 1)."""
    document, page = new_id(), new_id()
    await conn.execute(
        "INSERT INTO app.document (id, organization_id, slug, title, author_id, origin,"
        " created_by) VALUES ($1, $2, 'other-doc', 'Autre', $3, 'direct', $3)",
        document, ORG_A, USER_A,
    )  # fmt: skip
    await conn.execute(
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, 1, $4)",
        page, ORG_A, document, USER_A,
    )  # fmt: skip
    await conn.execute(
        "UPDATE app.document SET next_page_number = next_page_number + 1 WHERE id = $1", document
    )
    await conn.execute(
        "UPDATE app.page SET state = 'archived', number = 1, draft_position = NULL,"
        " sealed_hash = repeat('c', 64), archived_at = now(), archived_by = $2,"
        " archival_file_id = $3 WHERE id = $1",
        page, USER_A, row_id("archive_file", ORG_A),
    )  # fmt: skip
    return document, page


# --- trg_publication_page_number (R6) ---------------------------------------------------------


async def test_an_archived_page_of_the_document_under_its_number_is_accepted(
    conn: asyncpg.Connection,
):
    publication = await _publication(conn)
    await conn.execute(PAGE, new_id(), ORG_A, publication, SEALED_A, 1, [], True, HASH)
    page = await draft_page(conn)
    number = await archive(conn, page)
    block = new_id()
    await conn.execute(PAGE, new_id(), ORG_A, publication, page, number, [block], False, HASH)


async def test_another_number_is_refused(conn: asyncpg.Connection):
    publication = await _publication(conn)
    for number in (2, 0):
        await fails(
            conn, "public_number_mismatch", PAGE,
            new_id(), ORG_A, publication, SEALED_A, number, [], True, HASH,
        )  # fmt: skip


async def test_a_draft_page_is_refused(conn: asyncpg.Connection):
    publication = await _publication(conn)
    page = await draft_page(conn)
    await fails(
        conn, "public_number_mismatch", PAGE,
        new_id(), ORG_A, publication, page, 1, [], True, HASH,
    )  # fmt: skip


async def test_a_page_of_another_document_is_refused(conn: asyncpg.Connection):
    publication = await _publication(conn)
    _, foreign_page = await _other_document_archived_page(conn)
    await fails(
        conn, "public_number_mismatch", PAGE,
        new_id(), ORG_A, publication, foreign_page, 1, [], True, HASH,
    )  # fmt: skip


# --- Constraints ------------------------------------------------------------------------------


async def test_full_page_matches_an_empty_block_list(conn: asyncpg.Connection):
    publication = await _publication(conn)
    await fails(
        conn, "ck_publication_page_full", PAGE,
        new_id(), ORG_A, publication, SEALED_A, 1, [new_id()], True, HASH,
    )  # fmt: skip
    await fails(
        conn, "ck_publication_page_full", PAGE,
        new_id(), ORG_A, publication, SEALED_A, 1, [], False, HASH,
    )  # fmt: skip


@pytest.mark.parametrize("digest", ["A" * 64, "a" * 63 + "g", "a" * 63 + " "])
async def test_hashes_are_lowercase_hex(conn: asyncpg.Connection, digest: str):
    publication = await _publication(conn)
    await fails(
        conn, "ck_publication_page_sha256", PAGE,
        new_id(), ORG_A, publication, SEALED_A, 1, [], True, digest,
    )  # fmt: skip
    await fails(
        conn, "ck_public_representation_sha256", REPRESENTATION,
        new_id(), ORG_A, PUBLICATION_PAGE_A, "public_copy", digest, 1,
    )  # fmt: skip


async def test_representation_kind_and_cleaning_version(conn: asyncpg.Connection):
    for kind in ("public_copy", "light_copy", "thumbnail", "public_text", "word_positions"):
        await conn.execute(REPRESENTATION, new_id(), ORG_A, PUBLICATION_PAGE_A, kind, HASH, 1)
    await fails(
        conn, "ck_public_representation_kind", REPRESENTATION,
        new_id(), ORG_A, PUBLICATION_PAGE_A, "original", HASH, 1,
    )  # fmt: skip
    await fails(
        conn, "ck_public_representation_cleaning_version", REPRESENTATION,
        new_id(), ORG_A, PUBLICATION_PAGE_A, "public_copy", HASH, 0,
    )  # fmt: skip


@pytest.mark.parametrize(
    ("state", "ended"),
    [("withdrawn", False), ("expired", False), ("published", True), ("suspended", True)],
)
async def test_ended_at_goes_with_the_end_states(conn: asyncpg.Connection, state: str, ended: bool):
    await conn.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.CheckViolationError, match="ck_publication_ended"):
        await _publication(conn, state=state, ended=ended)
    await conn.execute("ROLLBACK TO SAVEPOINT s")


async def test_download_terms_and_one_publication_per_request(conn: asyncpg.Connection):
    await fails(
        conn, "ck_publication_download_terms", PUBLICATION,
        new_id(), ORG_A, await _request(conn), DOCUMENT_A, "x", "published", "free", None,
    )  # fmt: skip
    await fails(
        conn, "uq_publication_request", PUBLICATION,
        new_id(), ORG_A, row_id("publication_request", ORG_A), DOCUMENT_A, "y", "published",
        "view_only", None,
    )  # fmt: skip


async def test_history_event_is_from_the_catalogue(conn: asyncpg.Connection):
    await conn.execute(HISTORY, new_id(), ORG_A, PUBLICATION_A, "PAGE_ADDED")
    await conn.execute(HISTORY, new_id(), ORG_A, PUBLICATION_A, "UPDATED")  # E12.1c2
    await fails(
        conn, "ck_publication_history_event", HISTORY, new_id(), ORG_A, PUBLICATION_A, "DELETED"
    )


# --- DB-18 ------------------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["published", "suspended"])
async def test_an_active_slug_is_unique(conn: asyncpg.Connection, state: str):
    await conn.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.UniqueViolationError, match="uq_publication_active_slug"):
        await _publication(conn, "fictive", state=state)
    await conn.execute("ROLLBACK TO SAVEPOINT s")


async def test_a_slug_is_reusable_after_withdrawal(conn: asyncpg.Connection):
    await conn.execute(
        "UPDATE app.publication SET state = 'withdrawn', ended_at = now() WHERE id = $1",
        PUBLICATION_A,
    )
    await _publication(conn, "fictive")
    await _publication(conn, "fictive", state="expired", ended=True)


# --- Rights of app_rw (ADR 0067) --------------------------------------------------------------


async def test_app_rw_updates_only_the_end_of_life(app_rw: asyncpg.Connection):
    await app_rw.execute(
        "UPDATE app.publication SET state = 'suspended' WHERE id = $1", PUBLICATION_A
    )
    # The options of a publication in force (E12.1c2, ADR 0085).
    await app_rw.execute(
        "UPDATE app.publication SET expires_at = now() + interval '1 day',"
        " download_terms = 'download_allowed' WHERE id = $1",
        PUBLICATION_A,
    )
    await app_rw.execute(
        "UPDATE app.publication SET state = 'withdrawn', ended_at = now() WHERE id = $1",
        PUBLICATION_A,
    )
    await app_rw.execute(
        "UPDATE app.publication_page SET withdrawn_at = now() WHERE id = $1", PUBLICATION_PAGE_A
    )
    await app_rw.execute(
        "UPDATE app.public_representation SET deleted_at = now() WHERE id = $1", REPRESENTATION_A
    )
    refused = (
        ("UPDATE app.publication SET public_slug = 'x' WHERE id = $1", PUBLICATION_A),
        ("UPDATE app.publication SET published_at = now() WHERE id = $1", PUBLICATION_A),
        ("UPDATE app.publication_page SET public_sha256 = $2 WHERE id = $1", PUBLICATION_PAGE_A),
        ("UPDATE app.publication_page SET public_number = 2 WHERE id = $1", PUBLICATION_PAGE_A),
        ("UPDATE app.public_representation SET sha256 = $2 WHERE id = $1", REPRESENTATION_A),
        (
            "UPDATE app.public_representation SET public_object_key = 'x' WHERE id = $1",
            REPRESENTATION_A,
        ),
    )
    for sql, target in refused:
        args = (target, HASH) if "$2" in sql else (target,)
        await app_rw.execute("SAVEPOINT s")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await app_rw.execute(sql, *args)
        await app_rw.execute("ROLLBACK TO SAVEPOINT s")


@pytest.mark.parametrize(
    "table", ["publication", "publication_page", "public_representation", "publication_history"]
)
async def test_app_rw_never_deletes(app_rw: asyncpg.Connection, table: str):
    assert not await app_rw.fetchval(
        "SELECT has_table_privilege(('app.' || $1)::regclass, 'DELETE')", table
    )
    await app_rw.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await app_rw.execute(f"DELETE FROM app.{table}")  # noqa: S608 - fixed table names
    await app_rw.execute("ROLLBACK TO SAVEPOINT s")


# --- History, append-only (R17) ---------------------------------------------------------------


async def test_history_is_append_only_for_everyone(conn: asyncpg.Connection):
    """`app_rw` is refused by the grants, the owner by `trg_a_append_only`: both refuse."""
    for sql in (
        "UPDATE app.publication_history SET event = 'WITHDRAWN' WHERE id = $1",
        "DELETE FROM app.publication_history WHERE id = $1",
    ):
        await conn.execute("SAVEPOINT s")
        with pytest.raises(asyncpg.PostgresError):
            await conn.execute(sql, HISTORY_A)
        await conn.execute("ROLLBACK TO SAVEPOINT s")
    await conn.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.PostgresError):
        await conn.execute("TRUNCATE app.publication_history")
    await conn.execute("ROLLBACK TO SAVEPOINT s")


async def test_the_owner_is_refused_by_the_trigger(kimoko_postgres_at_head: KimokoPostgres):
    async for owner in connection(kimoko_postgres_at_head, "owner"):
        for sql in (
            "UPDATE app.publication_history SET event = 'WITHDRAWN' WHERE id = $1",
            "DELETE FROM app.publication_history WHERE id = $1",
        ):
            await fails(owner, "append_only", sql, HISTORY_A)
        await fails(owner, "append_only", "TRUNCATE app.publication_history")


async def test_the_owner_sees_no_other_organisation(kimoko_postgres_at_head: KimokoPostgres):
    """FORCE ROW LEVEL SECURITY: the owner in A sees nothing of B in the four tables."""
    async for owner in connection(kimoko_postgres_at_head, "owner"):
        for table in ("publication", "publication_page", "public_representation"):
            count = await owner.fetchval(
                f"SELECT count(*) FROM app.{table} WHERE organization_id = $1",  # noqa: S608
                ORG_B,
            )
            assert count == 0
        assert (
            await owner.fetchval(
                "SELECT count(*) FROM app.publication_history WHERE organization_id = $1", ORG_B
            )
            == 0
        )
