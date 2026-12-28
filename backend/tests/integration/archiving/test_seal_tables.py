"""`page_seal` and `page_key` as `app_rw` and as owner (E5.4a; DATABASE_DESIGN §10, §14).

INV-1, INV-6, H-02.

A seal is added once and never changed, the owner included; it matches the page it seals. A page
key is shredded once (`wrapped_dek -> NULL`) and never restored, changed or deleted; only the key of
a withdrawn page whose executed request asks for it is shredded (E12.4c, ADR 0091).
Direct SQL on purpose: the services come with E5.4b/c.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, ORG_B, USERS, row_id, seed_two_organizations, set_scope

pytestmark = pytest.mark.docker

USER_A = USERS[ORG_A]
PAGE_A = row_id("page", ORG_A)  # a draft, with a key
SEALED_A = row_id("sealed_page", ORG_A)  # archived and sealed
SEALED_B = row_id("sealed_page", ORG_B)
MANIFEST_A = row_id("manifest", ORG_A)
MANIFEST_B = row_id("manifest", ORG_B)
ARCHIVE_A = row_id("archive_file", ORG_A)

INSERT_SEAL = (
    "INSERT INTO app.page_seal (page_id, organization_id, manifest_file_id, manifest_sha256,"
    " sealed_at, sealed_by, audit_entry_id) VALUES ($1, $2, $3, $4, now(), $5, $6)"
)
SHRED = (
    "UPDATE app.page_key SET wrapped_dek = NULL, shredded_at = now(), shredded_by = $2"
    " WHERE page_id = $1"
)
USER_B = USERS[ORG_B]  # a second approver: the two approvals are two people


async def _connection(pg: KimokoPostgres, role: str) -> AsyncIterator[asyncpg.Connection]:
    connection = (
        await owner_connection(pg)
        if role == "owner"
        else await asyncpg.connect(pg.dsn("app_rw", "kimoko_private"))
    )
    transaction = connection.transaction()
    await transaction.start()
    await seed_two_organizations(connection)
    await set_scope(connection, org=ORG_A, user=USER_A)
    yield connection
    await transaction.rollback()
    await connection.close()


@pytest.fixture
async def conn(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    async for connection in _connection(kimoko_postgres_at_head, "app_rw"):
        yield connection


@pytest.fixture
async def owner(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    async for connection in _connection(kimoko_postgres_at_head, "owner"):
        yield connection


async def _fails(conn: asyncpg.Connection, message: str, sql: str, *args: object) -> None:
    await conn.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.PostgresError) as raised:
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT s")
    assert message in str(raised.value)


async def _archived_page(conn: asyncpg.Connection, number: int, sealed_hash: str) -> UUID:
    """An archived page without seal, archived the way the service will (counter, then page).

    `number` only varies the draft position; the number is the one the counter just left (DB-22).
    """
    page = new_id()
    document = row_id("document", ORG_A)
    await conn.execute(
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, $4, $5)",
        page, ORG_A, document, number + 10, USER_A,
    )  # fmt: skip
    taken = await conn.fetchval(
        "UPDATE app.document SET next_page_number = next_page_number + 1 WHERE id = $1"
        " RETURNING next_page_number - 1",
        document,
    )
    await conn.execute(
        "UPDATE app.page SET state = 'archived', number = $2, draft_position = NULL,"
        " sealed_hash = $3, archived_at = now(), archived_by = $4, archival_file_id = $5"
        " WHERE id = $1",
        page, taken, sealed_hash, USER_A, ARCHIVE_A,
    )  # fmt: skip
    return page


async def _withdrawn(conn: asyncpg.Connection, *, crypto_shred: bool = True) -> UUID:
    """An archived page with its key, withdrawn by an executed request (H-02, DB-15)."""
    page = await _archived_page(conn, 7, "c" * 64)
    await conn.execute(
        "INSERT INTO app.page_key (page_id, organization_id, kek_ref, wrapped_dek)"
        " VALUES ($1, $2, 'local/keys/x:v1', '\\x01')",
        page, ORG_A,
    )  # fmt: skip
    await conn.execute(
        "INSERT INTO app.page_withdrawal (id, organization_id, page_id, reason_code, reason_text,"
        " public_notice, crypto_shred, requested_by, approved_by_admin, approved_by_admin_at,"
        " approved_by_archivist, approved_by_archivist_at, executed_at)"
        " VALUES ($1, $2, $3, 'legal_obligation', 'Décision de justice.', 'Page retirée.', $4,"
        " $5, $5, now(), $6, now(), now())",
        new_id(), ORG_A, page, crypto_shred, USER_A, USER_B,
    )  # fmt: skip
    await conn.execute("UPDATE app.page SET state = 'withdrawn' WHERE id = $1", page)
    return page


# --- page_seal ---------------------------------------------------------------------------------


async def test_a_seal_matching_its_page_is_inserted_and_read(conn: asyncpg.Connection):
    page = await _archived_page(conn, 5, "a" * 64)
    await conn.execute(INSERT_SEAL, page, ORG_A, MANIFEST_A, "a" * 64, USER_A, new_id())
    row = await conn.fetchrow("SELECT * FROM app.page_seal WHERE page_id = $1", page)
    assert row is not None
    assert (row["manifest_version"], row["hash_algorithm"], row["tsa_token"]) == (1, "sha256", None)


async def test_a_seal_with_another_hash_than_the_page_is_refused(conn: asyncpg.Connection):
    page = await _archived_page(conn, 5, "a" * 64)
    await _fails(
        conn, "seal_mismatch", INSERT_SEAL, page, ORG_A, MANIFEST_A, "b" * 64, USER_A, new_id()
    )


async def test_a_draft_page_cannot_be_sealed(conn: asyncpg.Connection):
    await _fails(
        conn, "seal_mismatch", INSERT_SEAL, PAGE_A, ORG_A, MANIFEST_A, "a" * 64, USER_A, new_id()
    )


async def test_a_page_is_sealed_once(conn: asyncpg.Connection):
    await _fails(
        conn, "pk_page_seal", INSERT_SEAL, SEALED_A, ORG_A, MANIFEST_A, "e" * 64, USER_A, new_id()
    )


async def test_the_manifest_file_must_belong_to_the_organization(conn: asyncpg.Connection):
    page = await _archived_page(conn, 5, "a" * 64)
    # Org B's manifest: invisible under A's context, so the trigger cannot find it.
    await _fails(
        conn, "seal_mismatch", INSERT_SEAL, page, ORG_A, MANIFEST_B, "a" * 64, USER_A, new_id()
    )


async def test_a_seal_cannot_point_at_a_page_of_another_organization(conn: asyncpg.Connection):
    await _fails(
        conn, "seal_mismatch", INSERT_SEAL, SEALED_B, ORG_A, MANIFEST_A, "e" * 64, USER_A, new_id()
    )  # fmt: skip  (the trigger cannot see B's page; the composite key is the second guard)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE app.page_seal SET sealed_by = sealed_by",
        "DELETE FROM app.page_seal",
        "TRUNCATE app.page_seal",
    ],
)
async def test_app_rw_can_neither_change_nor_delete_a_seal(conn: asyncpg.Connection, sql: str):
    await _fails(conn, "permission denied", sql)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE app.page_seal SET sealed_by = sealed_by",
        "DELETE FROM app.page_seal",
        "TRUNCATE app.page_seal",
    ],
)
async def test_the_owner_cannot_either(owner: asyncpg.Connection, sql: str):
    assert await owner.fetchval("SELECT count(*) FROM app.page_seal") == 1
    await _fails(owner, "append_only", sql)


async def test_a_seal_of_another_organization_is_not_visible(conn: asyncpg.Connection):
    assert await conn.fetchval("SELECT count(*) FROM app.page_seal") == 1
    assert await conn.fetchval("SELECT page_id FROM app.page_seal") == SEALED_A
    assert (
        await conn.fetchval("SELECT count(*) FROM app.page_seal WHERE page_id = $1", SEALED_B) == 0
    )


# --- page_key ----------------------------------------------------------------------------------


async def test_a_key_is_inserted_for_a_draft_and_read(conn: asyncpg.Connection):
    row = await conn.fetchrow("SELECT * FROM app.page_key WHERE page_id = $1", PAGE_A)
    assert row is not None
    assert row["wrapped_dek"] == b"\x01"
    assert (row["shredded_at"], row["shredded_by"]) == (None, None)
    assert await conn.fetchval("SELECT count(*) FROM app.page_key") == 1  # not B's


async def test_a_key_cannot_belong_to_a_page_of_another_organization(conn: asyncpg.Connection):
    await _fails(
        conn, "fk_page_key_page",
        "INSERT INTO app.page_key (page_id, organization_id, kek_ref, wrapped_dek)"
        " VALUES ($1, $2, 'local/keys/x:v1', '\\x01')",
        SEALED_B, ORG_A,
    )  # fmt: skip


async def test_a_key_is_shredded_once(conn: asyncpg.Connection):
    page = await _withdrawn(conn)
    await conn.execute(SHRED, page, USER_A)
    row = await conn.fetchrow("SELECT * FROM app.page_key WHERE page_id = $1", page)
    assert row is not None
    assert row["wrapped_dek"] is None
    assert row["shredded_by"] == USER_A
    assert row["shredded_at"] is not None
    await _fails(conn, "page_key_immutable", SHRED, page, USER_A)  # second shredding


async def test_a_shredded_key_is_never_restored(conn: asyncpg.Connection):
    page = await _withdrawn(conn)
    await conn.execute(SHRED, page, USER_A)
    await _fails(
        conn, "page_key_immutable",
        "UPDATE app.page_key SET wrapped_dek = '\\x02', shredded_at = NULL, shredded_by = NULL"
        " WHERE page_id = $1",
        page,
    )  # fmt: skip


async def test_only_the_key_of_a_page_withdrawn_for_erasure_is_shredded(
    conn: asyncpg.Connection,
):
    """E12.4c (ADR 0091): a draft, an archived page, a withdrawal without erasure keep their key."""
    await _fails(conn, "page_key_shred_refused", SHRED, PAGE_A, USER_A)  # a draft
    archived = await _archived_page(conn, 8, "d" * 64)
    await conn.execute(
        "INSERT INTO app.page_key (page_id, organization_id, kek_ref, wrapped_dek)"
        " VALUES ($1, $2, 'local/keys/x:v1', '\\x01')",
        archived, ORG_A,
    )  # fmt: skip
    await _fails(conn, "page_key_shred_refused", SHRED, archived, USER_A)
    kept = await _withdrawn(conn, crypto_shred=False)
    await _fails(conn, "page_key_shred_refused", SHRED, kept, USER_A)


async def test_the_owner_cannot_shred_another_key_either(owner: asyncpg.Connection):
    await _fails(owner, "page_key_shred_refused", SHRED, PAGE_A, USER_A)


async def test_a_key_cannot_be_replaced_while_alive(conn: asyncpg.Connection):
    await _fails(conn, "page_key_immutable", "UPDATE app.page_key SET wrapped_dek = '\\x02'")


async def test_shredding_fields_go_together(conn: asyncpg.Connection):
    page = await _archived_page(conn, 5, "a" * 64)
    await _fails(
        conn, "ck_page_key_shred",
        "INSERT INTO app.page_key (page_id, organization_id, kek_ref) VALUES ($1, $2, 'k:v1')",
        page, ORG_A,
    )  # fmt: skip
    await _fails(
        conn, "ck_page_key_shred_by",
        "UPDATE app.page_key SET wrapped_dek = NULL, shredded_at = now()",
    )  # fmt: skip


async def test_app_rw_cannot_change_the_kek_or_delete_a_key(conn: asyncpg.Connection):
    await _fails(conn, "permission denied", "UPDATE app.page_key SET kek_ref = 'other'")
    await _fails(conn, "permission denied", "DELETE FROM app.page_key")
    await _fails(conn, "permission denied", "TRUNCATE app.page_key")


async def test_the_owner_cannot_change_the_kek_or_delete_a_key(owner: asyncpg.Connection):
    await _fails(owner, "page_key_immutable", "UPDATE app.page_key SET kek_ref = 'other'")
    await _fails(owner, "page_key_immutable", "DELETE FROM app.page_key")
    await _fails(owner, "page_key_immutable", "TRUNCATE app.page_key")


async def test_rights_of_app_rw(conn: asyncpg.Connection):
    rights = await conn.fetchrow(
        "SELECT has_table_privilege('app.page_seal', 'SELECT, INSERT') AS seal_rw,"
        " has_table_privilege('app.page_seal', 'UPDATE') OR has_table_privilege('app.page_seal',"
        " 'DELETE') OR has_table_privilege('app.page_seal', 'TRUNCATE') AS seal_more,"
        " has_table_privilege('app.page_key', 'SELECT, INSERT') AS key_rw,"
        " has_table_privilege('app.page_key', 'UPDATE') OR has_table_privilege('app.page_key',"
        " 'DELETE') OR has_table_privilege('app.page_key', 'TRUNCATE') AS key_more,"
        " has_column_privilege('app.page_key', 'wrapped_dek', 'UPDATE') AS dek_update,"
        " has_column_privilege('app.page_key', 'kek_ref', 'UPDATE') AS kek_update"
    )
    assert rights is not None
    assert dict(rights) == {
        "seal_rw": True,
        "seal_more": False,
        "key_rw": True,
        "key_more": False,
        "dek_update": True,
        "kek_update": False,
    }
