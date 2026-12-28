"""E11.1 tables of kimoko_public (DATABASE_DESIGN.md §16, ADR 0066), on the real roles.

public_reader only reads, publisher_writer writes (INV-3, ARCH-07); the checks guard what the
publisher may write (H-02 notice, DB-18 active slug, DB-26 deleted OAI records). Each test runs
in a transaction rolled back at the end, so the tests do not depend on one another.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID

import asyncpg
import pytest

from tests.fixtures.postgres import KimokoPostgres, alembic

pytestmark = pytest.mark.docker

TABLES = ("organization", "publication", "page", "block", "search_entry", "oai_record")
KEYS = {
    "organization": "id",
    "publication": "id",
    "page": "id",
    "block": "id",
    "search_entry": "page_id",
    "oai_record": "identifier",
}
ORG = UUID("0193a1b2-0000-7000-8000-0000000000a1")
PUBLICATION = UUID("0193a1b2-0000-7000-8000-0000000000b1")
OTHER_PUBLICATION = UUID("0193a1b2-0000-7000-8000-0000000000b2")
PAGE = UUID("0193a1b2-0000-7000-8000-0000000000c1")
BLOCK = UUID("0193a1b2-0000-7000-8000-0000000000d1")
AT = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)
SHA = "a" * 64
OAI_ID = "oai:kimoko.test:fonds-test/journal"


@pytest.fixture(scope="module")
def at_head(kimoko_postgres: KimokoPostgres) -> KimokoPostgres:
    for tree in ("private", "public"):
        alembic(kimoko_postgres, tree, "upgrade", "head")
    return kimoko_postgres


async def _connect(pg: KimokoPostgres, role: str, database: str) -> asyncpg.Connection:
    return await asyncpg.connect(pg.dsn(role, database))


@pytest.fixture
async def writer(at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await _connect(at_head, "publisher_writer", "kimoko_public")
    tx = conn.transaction()
    await tx.start()
    yield conn
    await tx.rollback()
    await conn.close()


@pytest.fixture
async def reader(at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await _connect(at_head, "public_reader", "kimoko_public")
    yield conn
    await conn.close()


async def _organization(conn: asyncpg.Connection) -> None:
    await conn.execute(
        "INSERT INTO pub.organization (id, slug, name) VALUES ($1, 'fonds-test', 'Fonds test')",
        ORG,
    )


async def _publication(
    conn: asyncpg.Connection,
    publication_id: UUID = PUBLICATION,
    slug: str = "journal",
    *,
    is_active: bool = True,
    page_count: int = 1,
) -> None:
    await conn.execute(
        "INSERT INTO pub.publication (id, organization_id, slug, title, published_at,"
        " download_terms, public_page_count, is_active, updated_at)"
        " VALUES ($1, $2, $3, 'Journal de terrain', $4, 'consultation', $5, $6, $4)",
        publication_id,
        ORG,
        slug,
        AT,
        page_count,
        is_active,
    )


async def _page(
    conn: asyncpg.Connection,
    page_id: UUID = PAGE,
    number: int = 1,
    *,
    sha: str | None = SHA,
    notice: str | None = None,
    copy_key: str | None = "pub/copy.pdf",
) -> None:
    await conn.execute(
        "INSERT INTO pub.page (id, publication_id, number, archived_at, citation,"
        " public_identifier, is_partial, is_withdrawn_notice, withdrawn_notice,"
        " public_copy_key, public_sha256)"
        " VALUES ($1, $2, $3, $4, 'Journal, page 1, archivée le 23/12/2026',"
        " 'fonds-test/journal/p/1', false, $5, $6, $7, $8)",
        page_id,
        PUBLICATION,
        number,
        AT,
        notice is not None,
        notice,
        copy_key,
        sha,
    )


async def _block(conn: asyncpg.Connection, block_id: UUID = BLOCK, position: int = 1) -> None:
    await conn.execute(
        "INSERT INTO pub.block (id, page_id, position, type, text_html, status, origin,"
        " validation_level, is_unsourced)"
        " VALUES ($1, $2, $3, 'text', '<p>Texte</p>', 'documented_fact', 'human',"
        " 'validated', true)",
        block_id,
        PAGE,
        position,
    )


async def _search_entry(conn: asyncpg.Connection, title: str, text: str) -> None:
    await conn.execute(
        "INSERT INTO pub.search_entry (page_id, publication_id, organization_id, title_cache,"
        " public_text) VALUES ($1, $2, $3, $4, $5)",
        PAGE,
        PUBLICATION,
        ORG,
        title,
        text,
    )


async def _oai(conn: asyncpg.Connection, *, is_deleted: bool, metadata: str | None) -> None:
    await conn.execute(
        "INSERT INTO pub.oai_record (identifier, publication_id, set_spec, datestamp,"
        " is_deleted, metadata_dc) VALUES ($1, $2, 'fonds-test', $3, $4, $5::jsonb)",
        OAI_ID,
        PUBLICATION,
        AT,
        is_deleted,
        metadata,
    )


async def _full_publication(conn: asyncpg.Connection) -> None:
    await _organization(conn)
    await _publication(conn)
    await _page(conn)
    await _block(conn)
    await _search_entry(conn, "Journal de terrain", "Une école au village")
    await _oai(conn, is_deleted=False, metadata='{"title": "Journal de terrain"}')


async def test_public_tables_exist_without_rls(at_head: KimokoPostgres):
    owner = await _connect(at_head, "app_owner", "kimoko_public")
    try:
        rows = await owner.fetch(
            "SELECT relname, relrowsecurity FROM pg_class"
            " WHERE relnamespace = 'pub'::regnamespace AND relkind = 'r'"
        )
    finally:
        await owner.close()
    # `incoming_report` (E12.2a1, ADR 0086): write-only for the reader, tested in test_migrations.
    expected = dict.fromkeys((*TABLES, "incoming_report"), False)
    assert {r["relname"]: r["relrowsecurity"] for r in rows} == expected


async def test_reader_reads_but_never_writes(reader: asyncpg.Connection):
    for table in TABLES:
        sql = f"SELECT count(*) FROM pub.{table}"  # noqa: S608
        assert await reader.fetchval(sql) == 0
    statements = (
        "INSERT INTO pub.organization (id, slug, name) VALUES (gen_random_uuid(), 'x', 'x')",
        *(f"UPDATE pub.{t} SET {c} = {c}" for t, c in KEYS.items()),  # noqa: S608
        *(f"DELETE FROM pub.{table}" for table in TABLES),  # noqa: S608
        "CREATE TABLE pub.zz_reader (id int)",
    )
    for statement in statements:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await reader.execute(statement)


async def test_writer_inserts_upserts_and_deletes(writer: asyncpg.Connection):
    await _full_publication(writer)
    await writer.execute(
        "INSERT INTO pub.publication (id, organization_id, slug, title, published_at,"
        " download_terms, public_page_count, updated_at)"
        " VALUES ($1, $2, 'journal', 'Titre corrigé', $3, 'consultation', 1, $3)"
        " ON CONFLICT (id) DO UPDATE SET title = EXCLUDED.title",
        PUBLICATION,
        ORG,
        AT,
    )
    assert await writer.fetchval("SELECT title FROM pub.publication") == "Titre corrigé"
    assert await writer.fetchval("SELECT count(*) FROM pub.publication") == 1
    for table in reversed(TABLES):
        await writer.execute(f"DELETE FROM pub.{table}")  # noqa: S608
        sql = f"SELECT count(*) FROM pub.{table}"  # noqa: S608
        assert await writer.fetchval(sql) == 0
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await writer.execute("CREATE TABLE pub.zz_writer (id int)")


async def test_page_checks(writer: asyncpg.Connection):
    await _organization(writer)
    await _publication(writer)
    # H-02: a withdrawal notice never carries a public copy.
    with pytest.raises(asyncpg.CheckViolationError, match="ck_pub_page_notice"):
        async with writer.transaction():
            await _page(writer, notice="Page retirée le 23/12/2026")
    for sha in ("A" * 64, "a" * 63, "z" * 64):
        with pytest.raises(asyncpg.CheckViolationError, match="ck_pub_page_sha256"):
            async with writer.transaction():
                await _page(writer, sha=sha)
    with pytest.raises(asyncpg.CheckViolationError, match="ck_pub_page_number"):
        async with writer.transaction():
            await _page(writer, number=0)
    await _page(writer, notice="Page retirée le 23/12/2026", copy_key=None, sha=None)
    with pytest.raises(asyncpg.UniqueViolationError, match="uq_pub_page_number"):
        await _page(writer, UUID("0193a1b2-0000-7000-8000-0000000000c2"))


async def test_block_position_is_unique(writer: asyncpg.Connection):
    await _organization(writer)
    await _publication(writer)
    await _page(writer)
    await _block(writer)
    with pytest.raises(asyncpg.UniqueViolationError, match="uq_pub_block_position"):
        await _block(writer, UUID("0193a1b2-0000-7000-8000-0000000000d2"))


async def test_publication_page_count_is_not_negative(writer: asyncpg.Connection):
    await _organization(writer)
    with pytest.raises(asyncpg.CheckViolationError, match="ck_pub_publication_page_count"):
        await _publication(writer, page_count=-1)


async def test_active_slug_is_unique_but_reusable_after_withdrawal(writer: asyncpg.Connection):
    await _organization(writer)
    await _publication(writer)
    with pytest.raises(asyncpg.UniqueViolationError, match="uq_pub_publication_active_slug"):
        async with writer.transaction():
            await _publication(writer, OTHER_PUBLICATION)
    await writer.execute("UPDATE pub.publication SET is_active = false WHERE id = $1", PUBLICATION)
    await _publication(writer, OTHER_PUBLICATION)  # DB-18
    assert await writer.fetchval("SELECT count(*) FROM pub.publication WHERE slug = 'journal'") == 2


async def test_oai_record_metadata_follows_deletion(writer: asyncpg.Connection):
    for is_deleted, metadata in ((True, '{"title": "Journal"}'), (False, None)):
        with pytest.raises(asyncpg.CheckViolationError, match="ck_pub_oai_record_deleted"):
            async with writer.transaction():
                await _oai(writer, is_deleted=is_deleted, metadata=metadata)
    # DB-26: a deleted record needs no publication row.
    await _oai(writer, is_deleted=True, metadata=None)
    assert await writer.fetchval("SELECT is_deleted FROM pub.oai_record") is True


async def test_parents_are_not_deleted_in_cascade(writer: asyncpg.Connection):
    await _organization(writer)
    await _publication(writer)
    await _page(writer)
    with pytest.raises(asyncpg.ForeignKeyViolationError, match="fk_pub_page_publication_id"):
        await writer.execute("DELETE FROM pub.publication WHERE id = $1", PUBLICATION)


MATCH = (
    "SELECT count(*) FROM pub.search_entry"
    " WHERE search_vector @@ websearch_to_tsquery('pub.french_unaccent', $1)"
)
RANK = (
    "SELECT ts_rank(search_vector, websearch_to_tsquery('pub.french_unaccent', $1))"
    " FROM pub.search_entry"
)


async def test_search_vector_ignores_accents_and_weights_title(writer: asyncpg.Connection):
    await _full_publication(writer)
    assert await writer.fetchval(MATCH, "ecole") == 1
    in_title = await writer.fetchval(RANK, "terrain")
    in_text = await writer.fetchval(RANK, "village")
    assert in_title > in_text > 0
