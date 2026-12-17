"""`imported_file` and `import_page_preview` as `app_rw` (E7.1; DATABASE_DESIGN §11; ADR 0047).

The states of an import, the guards of its rows and the review of its pages. Direct SQL: the
services come with E7.3. The RLS of the two tables is covered by `tests/security`; INV-10 (no
import on a sealed document) and INV-1 (no effect on an archived page) are checked here too.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from kimoko.modules.archiving.domain.imports import (
    ImportState,
    can_transition,
    is_terminal,
)
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, ORG_B, USERS, row_id, seed_two_organizations, set_scope

pytestmark = pytest.mark.docker

USER_A = USERS[ORG_A]
IMPORT_A = row_id("imported_file", ORG_A)  # seeded, `converting`, with the preview 1
SEALED_PAGE_A = row_id("sealed_page", ORG_A)
S = ImportState


@pytest.fixture
async def conn(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    connection = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    transaction = connection.transaction()
    await transaction.start()
    await seed_two_organizations(connection)
    await set_scope(connection, org=ORG_A, user=USER_A)
    yield connection
    await transaction.rollback()
    await connection.close()


async def _fails(conn: asyncpg.Connection, message: str, sql: str, *args: object) -> None:
    await conn.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.PostgresError) as raised:
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT s")
    assert message in str(raised.value)


async def _outcome(conn: asyncpg.Connection, sql: str, *args: object) -> str | None:
    """`None` if the statement works, else the message of the database; nothing is kept."""
    await conn.execute("SAVEPOINT o")
    try:
        await conn.execute(sql, *args)
    except asyncpg.PostgresError as error:
        return str(error)
    finally:
        await conn.execute("ROLLBACK TO SAVEPOINT o")
    return None


async def _file(conn: asyncpg.Connection, role: str, bucket: str = "working") -> UUID:
    file_id = new_id()
    await conn.execute(
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, scan_state) VALUES ($1, $2, $3::app.storage_bucket, $4,"
        " $5::app.file_role, 'application/pdf', 3, repeat('3', 64), 'clean')",
        file_id, ORG_A, bucket, f"{ORG_A}/{file_id}", role,
    )  # fmt: skip
    return file_id


async def _document(conn: asyncpg.Connection, *, sealed: bool = False) -> UUID:
    document = new_id()
    await conn.execute(
        "INSERT INTO app.document (id, organization_id, slug, title, author_id, origin, created_by)"
        " VALUES ($1, $2, $3, 'Import', $4, 'import', $4)",
        document, ORG_A, f"imp-{document.hex[-12:]}", USER_A,
    )  # fmt: skip
    if sealed:
        await conn.execute(
            "UPDATE app.document SET state = 'sealed', sealed_at = now(), sealed_by = $2"
            " WHERE id = $1",
            document, USER_A,
        )  # fmt: skip
    return document


async def _insert_import(
    conn: asyncpg.Connection, document: UUID, original: UUID, state: str = "uploaded"
) -> UUID:
    import_id = new_id()
    await conn.execute(
        "INSERT INTO app.imported_file (id, organization_id, document_id, original_file_id,"
        " original_format, state, created_by) VALUES ($1, $2, $3, $4, 'application/pdf',"
        " $5::app.import_state, $6)",
        import_id, ORG_A, document, original, state, USER_A,
    )  # fmt: skip
    return import_id


async def _import(conn: asyncpg.Connection) -> UUID:
    return await _insert_import(conn, await _document(conn), await _file(conn, "import_original"))


async def _step(conn: asyncpg.Connection, import_id: UUID, target: S) -> None:
    sql, args = await _move(conn, import_id, target)
    await conn.execute(sql, *args)


async def _move(conn: asyncpg.Connection, import_id: UUID, target: S) -> tuple[str, list[object]]:
    """The `UPDATE` that moves an import to `target`, with the columns that state demands."""
    sql = "UPDATE app.imported_file SET state = $2::app.import_state"
    args: list[object] = [import_id, target.value]
    if target is S.AWAITING_REVIEW:
        sql += ", rendition_file_id = $3, conversion_engine = 'test-1', page_count = 1"
        args.append(await _file(conn, "import_rendition", "derivatives"))
    elif target is S.ACCEPTED:
        sql += ", accepted_at = now(), accepted_by = $3"
        args.append(USER_A)
    elif target is S.FAILED:
        sql += ", error_code = 'test_error'"
    return sql + " WHERE id = $1", args


_PATH = (S.SCANNING, S.CONVERTING, S.AWAITING_REVIEW, S.ACCEPTING, S.ACCEPTED)


async def _import_in(conn: asyncpg.Connection, state: S) -> UUID:
    """A new import brought to `state` by allowed transitions."""
    import_id = await _import(conn)
    if state is S.FAILED:
        route = (S.SCANNING, S.FAILED)
    elif state is S.REJECTED:
        route = (S.SCANNING, S.CONVERTING, S.AWAITING_REVIEW, S.REJECTED)
    elif state is S.UPLOADED:
        route = ()
    else:
        route = _PATH[: _PATH.index(state) + 1]
    for target in route:
        await _step(conn, import_id, target)
    return import_id


# --- the states ---------------------------------------------------------------------------------


async def test_the_database_allows_exactly_the_transitions_of_the_domain(conn: asyncpg.Connection):
    for source in ImportState:
        for target in ImportState:
            if source is target and not is_terminal(source):
                continue  # staying in a state is an ordinary update, not a transition
            import_id = await _import_in(conn, source)
            sql, args = await _move(conn, import_id, target)
            message = await _outcome(conn, sql, *args)
            if can_transition(source, target):
                assert message is None, (source, target, message)
            else:
                assert message is not None, (source, target)
                assert "import_transition_invalid" in message or "import_terminal" in message, (
                    source,
                    target,
                    message,
                )


async def test_a_terminal_import_is_frozen(conn: asyncpg.Connection):
    for state in (S.ACCEPTED, S.REJECTED, S.FAILED):
        import_id = await _import_in(conn, state)
        await _fails(
            conn, "import_terminal",
            "UPDATE app.imported_file SET unsourced_accepted = true WHERE id = $1", import_id,
        )  # fmt: skip


async def test_a_failed_import_says_why_and_a_reviewed_one_is_converted(conn: asyncpg.Connection):
    scanning = await _import_in(conn, S.SCANNING)
    await _fails(
        conn, "ck_imported_file_failed",
        "UPDATE app.imported_file SET state = 'failed' WHERE id = $1", scanning,
    )  # fmt: skip
    converting = await _import_in(conn, S.CONVERTING)
    await _fails(
        conn, "ck_imported_file_converted",
        "UPDATE app.imported_file SET state = 'awaiting_review' WHERE id = $1", converting,
    )  # fmt: skip


async def test_an_acceptance_carries_its_date_and_its_author(conn: asyncpg.Connection):
    accepting = await _import_in(conn, S.ACCEPTING)
    await _fails(
        conn, "ck_imported_file_accepted",
        "UPDATE app.imported_file SET state = 'accepted' WHERE id = $1", accepting,
    )  # fmt: skip
    await _fails(
        conn, "ck_imported_file_accepted_by",
        "UPDATE app.imported_file SET state = 'accepted', accepted_at = now() WHERE id = $1",
        accepting,
    )  # fmt: skip


# --- the rows -----------------------------------------------------------------------------------


async def test_an_import_starts_uploaded_on_an_open_document_with_its_original(
    conn: asyncpg.Connection,
):
    document, original = await _document(conn), await _file(conn, "import_original")
    sealed = await _document(conn, sealed=True)  # INV-10
    block_file = await _file(conn, "block_file")  # not an original
    await _fails(
        conn, "import_transition_invalid",
        "INSERT INTO app.imported_file (id, organization_id, document_id, original_file_id,"
        " original_format, state, created_by) VALUES ($1, $2, $3, $4, 'x', 'scanning', $5)",
        new_id(), ORG_A, document, original, USER_A,
    )  # fmt: skip
    await _fails(
        conn, "import_document_invalid", _INSERT, new_id(), ORG_A, sealed, original, USER_A
    )
    await _fails(
        conn, "import_file_invalid", _INSERT, new_id(), ORG_A, document, block_file, USER_A
    )
    # An original of the other organisation does not exist for this one (RLS): same refusal.
    other = row_id("import_original", ORG_B)
    await _fails(conn, "import_file_invalid", _INSERT, new_id(), ORG_A, document, other, USER_A)
    assert await _insert_import(conn, document, original)


_INSERT = (
    "INSERT INTO app.imported_file (id, organization_id, document_id, original_file_id,"
    " original_format, created_by) VALUES ($1, $2, $3, $4, 'application/pdf', $5)"
)


async def test_one_import_under_way_per_document_then_another_once_it_ended(
    conn: asyncpg.Connection,
):
    """R13: an imported document that is not sealed receives other files, one after the other."""
    document = await _document(conn)
    first = await _insert_import(conn, document, await _file(conn, "import_original"))
    second_original = await _file(conn, "import_original")
    await _fails(
        conn, "uq_imported_file_active_document",
        _INSERT, new_id(), ORG_A, document, second_original, USER_A,
    )  # fmt: skip
    await _step(conn, first, S.SCANNING)
    await _step(conn, first, S.FAILED)
    assert await _insert_import(conn, document, second_original)


async def test_the_columns_that_never_change_cannot_be_written(conn: asyncpg.Connection):
    other = await _document(conn)
    for column, value in (
        ("document_id", other),
        ("original_file_id", await _file(conn, "import_original")),
        ("created_by", USER_A),
        ("original_format", "text/plain"),
        ("organization_id", ORG_B),
    ):
        await _fails(
            conn, "permission denied",
            f"UPDATE app.imported_file SET {column} = $2 WHERE id = $1",  # noqa: S608
            IMPORT_A, value,
        )  # fmt: skip


async def test_an_import_and_its_previews_are_never_deleted(conn: asyncpg.Connection):
    await _fails(conn, "permission denied", "DELETE FROM app.import_page_preview")
    await _fails(conn, "permission denied", "DELETE FROM app.imported_file")


async def test_a_rendition_is_a_file_of_the_organisation_with_its_role(conn: asyncpg.Connection):
    converting = await _import_in(conn, S.CONVERTING)
    block_file = await _file(conn, "block_file")
    await _fails(
        conn, "import_file_invalid",
        "UPDATE app.imported_file SET rendition_file_id = $2 WHERE id = $1", converting, block_file,
    )  # fmt: skip


async def test_an_import_does_not_touch_an_archived_page(conn: asyncpg.Connection):
    """INV-1: the import of the seeded document leaves its archived page as it was."""
    before = await conn.fetchrow("SELECT * FROM app.page WHERE id = $1", SEALED_PAGE_A)
    await _import_in(conn, S.ACCEPTED)
    assert await conn.fetchrow("SELECT * FROM app.page WHERE id = $1", SEALED_PAGE_A) == before


# --- the pages of an import ----------------------------------------------------------------------


async def _preview(conn: asyncpg.Connection, import_id: UUID, index: int = 1) -> None:
    await conn.execute(
        "INSERT INTO app.import_page_preview (imported_file_id, organization_id, page_index,"
        " rendition_file_id, preview_file_id) VALUES ($1, $2, $3, $4, $5)",
        import_id, ORG_A, index,
        await _file(conn, "import_rendition", "derivatives"),
        await _file(conn, "thumbnail", "derivatives"),
    )  # fmt: skip


async def test_a_preview_is_made_while_converting_with_files_of_the_right_roles(
    conn: asyncpg.Connection,
):
    converting = await _import_in(conn, S.CONVERTING)
    await _preview(conn, converting)
    await _preview(conn, converting, 2)
    plain = await _file(conn, "block_file")
    thumb = await _file(conn, "thumbnail", "derivatives")
    insert = (
        "INSERT INTO app.import_page_preview (imported_file_id, organization_id, page_index,"
        " rendition_file_id, preview_file_id) VALUES ($1, $2, 3, $3, $4)"
    )
    await _fails(conn, "import_file_invalid", insert, converting, ORG_A, plain, thumb)
    rendition = await _file(conn, "import_rendition", "derivatives")
    await _fails(conn, "import_file_invalid", insert, converting, ORG_A, rendition, plain)
    await _fails(
        conn, "ck_import_page_preview_index",
        insert.replace("3, $3", "0, $3"), converting, ORG_A, rendition, thumb,
    )  # fmt: skip
    review = await _import_in(conn, S.AWAITING_REVIEW)
    await _fails(conn, "import_not_convertible", insert, review, ORG_A, rendition, thumb)


_EDIT = "UPDATE app.import_page_preview SET title = 'Titre fictif', reviewed = true"


async def test_the_metadata_of_a_page_changes_only_during_the_review(conn: asyncpg.Connection):
    where = " WHERE imported_file_id = $1 AND page_index = 1"
    await _fails(conn, "import_not_reviewable", _EDIT + where, IMPORT_A)  # still `converting`
    review = await _import_in(conn, S.CONVERTING)
    await _preview(conn, review)
    await _step(conn, review, S.AWAITING_REVIEW)
    await conn.execute(_EDIT + ", sensitivity = 'personal_data'" + where, review)
    await _step(conn, review, S.ACCEPTING)
    again = "UPDATE app.import_page_preview SET title = 'Autre titre'" + where  # noqa: S608
    await _fails(conn, "import_not_reviewable", again, review)
    rejected = await _import_in(conn, S.CONVERTING)
    await _preview(conn, rejected)
    await _step(conn, rejected, S.AWAITING_REVIEW)
    await _step(conn, rejected, S.REJECTED)
    await _fails(conn, "import_not_reviewable", again, rejected)


async def test_the_dates_of_a_page_follow_the_rules_of_a_page(conn: asyncpg.Connection):
    review = await _import_in(conn, S.CONVERTING)
    await _preview(conn, review)
    await _step(conn, review, S.AWAITING_REVIEW)
    where = " WHERE imported_file_id = $1 AND page_index = 1"
    await _fails(
        conn, "ck_import_page_preview_dates",
        "UPDATE app.import_page_preview SET date_precision = 'day',"  # noqa: S608
        " page_date_start = '2020-02-01', page_date_end = '2020-01-01'" + where, review,
    )  # fmt: skip
    await _fails(
        conn, "ck_import_page_preview_undated",
        "UPDATE app.import_page_preview SET page_date_start = '2020-01-01'"  # noqa: S608
        + where, review,
    )  # fmt: skip


async def test_the_page_created_by_the_acceptance_is_written_once_and_only_while_accepting(
    conn: asyncpg.Connection,
):
    review = await _import_in(conn, S.CONVERTING)
    await _preview(conn, review)
    await _preview(conn, review, 2)
    await _step(conn, review, S.AWAITING_REVIEW)
    link = "UPDATE app.import_page_preview SET created_page_id = $2 WHERE imported_file_id = $1"
    await _fails(conn, "import_not_reviewable", link + " AND page_index = 1", review, SEALED_PAGE_A)
    await _step(conn, review, S.ACCEPTING)
    await conn.execute(link + " AND page_index = 1", review, SEALED_PAGE_A)
    await conn.execute(link + " AND page_index = 1", review, SEALED_PAGE_A)  # a replay: no change
    other_page = row_id("page", ORG_A)  # another page of the organisation
    await _fails(conn, "import_not_reviewable", link + " AND page_index = 1", review, other_page)
    # A page is the product of one preview only.
    await _fails(conn, "uq_import_page_preview_created_page", link + " AND page_index = 2",
                 review, SEALED_PAGE_A)  # fmt: skip


async def test_the_files_of_a_preview_never_change(conn: asyncpg.Connection):
    other = await _file(conn, "import_rendition", "derivatives")
    review = await _import_in(conn, S.CONVERTING)
    await _preview(conn, review)
    await _step(conn, review, S.AWAITING_REVIEW)
    await _fails(
        conn, "permission denied",
        "UPDATE app.import_page_preview SET rendition_file_id = $2 WHERE imported_file_id = $1",
        review, other,
    )  # fmt: skip
