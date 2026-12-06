"""Provenance tables as `app_rw` (E4.1b; DATABASE_DESIGN §9, §14, §18.1).

Reference data (source types, DOM-08 transitions), sources linked to blocks, the append-only
`status_change`, and consents that are revoked once and never modified.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, ORG_B, USERS, row_id, seed_two_organizations, set_scope

pytestmark = pytest.mark.docker

USER_A = USERS[ORG_A]
BLOCK_A = row_id("block", ORG_A)
SOURCE_A = row_id("source", ORG_A)
CONSENT_A = row_id("consent", ORG_A)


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


# --- reference data ----------------------------------------------------------------------------


async def test_the_seven_source_types_exist_and_are_read_only(conn: asyncpg.Connection):
    codes = [
        r["code"] for r in await conn.fetch("SELECT code FROM app.source_type ORDER BY sort_order")
    ]
    assert codes == [
        "peer_reviewed",
        "institutional",
        "book",
        "technical_report",
        "testimony",
        "oral_source",
        "personal_document",
    ]
    await _fails(
        conn, "permission denied", "UPDATE app.source_type SET label_fr = 'x' WHERE code = 'book'"
    )
    await _fails(conn, "permission denied", "DELETE FROM app.validation_transition_rule")


async def test_the_initial_validation_transitions_are_dom_08(conn: asyncpg.Connection):
    rows = await conn.fetch(
        "SELECT from_level::text AS f, to_level::text AS t, required_role AS r"
        " FROM app.validation_transition_rule"
    )
    assert {(r["f"], r["t"], r["r"]) for r in rows} == {
        ("proposed", "under_review", "author"),
        ("proposed", "under_review", "archivist"),
        ("under_review", "validated", "archivist"),
        ("under_review", "rejected", "archivist"),
        ("validated", "contested", "archivist"),
        ("contested", "validated", "archivist"),
        ("contested", "rejected", "archivist"),
        ("rejected", "under_review", "archivist"),
    }


# --- source and block_source ---------------------------------------------------------------------


async def test_a_source_needs_a_known_type_a_reference_and_an_http_url(conn: asyncpg.Connection):
    insert = (
        "INSERT INTO app.source (id, organization_id, source_type_code, reference_text, url,"
        " created_by) VALUES ($1, $2, $3, $4, $5, $6)"
    )
    await _fails(
        conn, "fk_source_source_type_code", insert, new_id(), ORG_A, "blog", "r", None, USER_A
    )
    await _fails(conn, "ck_source_reference", insert, new_id(), ORG_A, "book", "", None, USER_A)
    await _fails(
        conn, "ck_source_url", insert, new_id(), ORG_A, "book", "r", "javascript:x", USER_A
    )
    await conn.execute(insert, new_id(), ORG_A, "book", "r", "https://example.org/a", USER_A)


async def test_a_source_points_to_an_archived_page_only(conn: asyncpg.Connection):
    await _fails(
        conn,
        "source_page_not_archived",
        "UPDATE app.source SET archived_page_id = $1 WHERE id = $2",
        row_id("page", ORG_A),  # a draft
        SOURCE_A,
    )


async def test_a_block_cannot_cite_a_source_of_another_organisation(conn: asyncpg.Connection):
    await _fails(
        conn,
        "fk_block_source_source",
        "INSERT INTO app.block_source (block_id, source_id, organization_id) VALUES ($1, $2, $3)",
        BLOCK_A,
        row_id("source", ORG_B),
        ORG_A,
    )
    await conn.execute("DELETE FROM app.block_source WHERE block_id = $1", BLOCK_A)  # draft: free


# --- status_change -------------------------------------------------------------------------------


async def test_status_changes_are_append_only_with_a_reason(conn: asyncpg.Connection):
    await _fails(
        conn,
        "ck_status_change_reason",
        "INSERT INTO app.status_change (id, organization_id, object_type, object_id, field,"
        " new_value, reason, changed_by) VALUES ($1, $2, 'block', $3, 'status', 'hypothesis',"
        " 'x', $4)",
        new_id(),
        ORG_A,
        BLOCK_A,
        USER_A,
    )
    await _fails(conn, "permission denied", "UPDATE app.status_change SET reason = 'autre raison'")
    await _fails(conn, "permission denied", "DELETE FROM app.status_change")


# --- consent -------------------------------------------------------------------------------------


async def test_consent_rules_are_checked(conn: asyncpg.Connection):
    insert = (
        "INSERT INTO app.consent (id, organization_id, page_id, subject_kind, subject_label_enc,"
        " consent_type, scope, declared_by)"
        " VALUES ($1, $2, $3, $4, '\\x01', $5, 'archive_only', $6)"
    )
    page = row_id("page", ORG_A)
    await _fails(
        conn,
        "ck_consent_fpic_proof",
        insert,
        new_id(),
        ORG_A,
        page,
        "community",
        "community_fpic",
        USER_A,
    )
    await _fails(
        conn,
        "ck_consent_subject_kind",
        insert,
        new_id(),
        ORG_A,
        page,
        "group",
        "image_rights",
        USER_A,
    )
    await _fails(
        conn,
        "ck_consent_target",
        "INSERT INTO app.consent (id, organization_id, subject_kind, subject_label_enc,"
        " consent_type, scope, declared_by) VALUES ($1, $2, 'person', '\\x01', 'image_rights',"
        " 'archive_only', $3)",
        new_id(),
        ORG_A,
        USER_A,
    )
    await _fails(
        conn,
        "fk_consent_page",
        insert,
        new_id(),
        ORG_A,
        row_id("page", ORG_B),
        "person",
        "image_rights",
        USER_A,
    )


async def test_a_consent_is_only_revoked_once_never_modified(conn: asyncpg.Connection):
    await _fails(
        conn,
        "permission denied",
        "UPDATE app.consent SET scope = 'educational_use' WHERE id = $1",
        CONSENT_A,
    )
    await _fails(conn, "permission denied", "DELETE FROM app.consent WHERE id = $1", CONSENT_A)
    await _fails(
        conn,
        "ck_consent_revocation",
        "UPDATE app.consent SET revoked_at = now() WHERE id = $1",
        CONSENT_A,
    )
    await conn.execute(
        "UPDATE app.consent SET revoked_at = now(), revoked_by = $2 WHERE id = $1",
        CONSENT_A,
        USER_A,
    )
    await _fails(
        conn,
        "consent_immutable",
        "UPDATE app.consent SET revoked_at = now() + interval '1 day', revoked_by = $2"
        " WHERE id = $1",
        CONSENT_A,
        USER_A,
    )


async def test_rows_stay_in_their_organisation(conn: asyncpg.Connection):
    await set_scope(conn, org=ORG_B, user=USERS[ORG_B])
    for table in ("source", "block_source", "status_change", "consent"):
        count = await conn.fetchval(
            f"SELECT count(*) FROM app.{table} WHERE organization_id = $1",  # noqa: S608
            ORG_A,
        )
        assert count == 0
