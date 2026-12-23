"""The publication tables as `app_rw` (E10.1; DATABASE_DESIGN §12; DB-16, DB-17, DB-27, INV-5).

Direct SQL: the services come with E10.2. The RLS of the six tables is covered by
`tests/security/test_rls_tenant_tables.py`; INV-11 on the view, by `tests/invariants`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_A, ORG_B, USERS, row_id, seed_two_organizations, set_scope

pytestmark = pytest.mark.docker

USER_A = USERS[ORG_A]
DOCUMENT_A = row_id("document", ORG_A)
REQUEST_A = row_id("publication_request", ORG_A)
RUN_A = row_id("publication_check_run", ORG_A)
RESULT_A = row_id("publication_check_result", ORG_A)

# DOMAIN_MODEL.md §9.12: code, family, severity, rejects definitively, active.
RULES = {
    "integrity.archived": ("integrity", "blocking", False, True),
    "integrity.hash": ("integrity", "blocking", False, True),
    "scope.exact": ("scope", "blocking", False, True),
    "security.antivirus": ("security", "blocking", True, True),
    "security.formats": ("security", "blocking", False, True),
    "privacy.pii": ("privacy", "blocking", False, True),
    "privacy.signatures": ("privacy", "warning", False, True),
    "hidden_metadata.strip": ("hidden_metadata", "blocking", False, True),
    "quality.legibility": ("quality", "warning", False, True),
    "identification.org_rights": ("identification", "blocking", False, True),
    "consent.required": ("consent", "blocking", False, True),
    "consent.sacred": ("consent", "blocking", True, True),
    "consent.living_person_sheet": ("consent", "blocking", False, False),  # DB-27
    "sources.unsourced": ("sources", "info", False, True),
}
TABLES = (
    "publication_request",
    "publication_scope_item",
    "publication_authorization",
    "publication_policy",
    "publication_check_run",
    "publication_check_result",
)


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


async def _result(conn: asyncpg.Connection, outcome: str, severity: str = "blocking") -> UUID:
    result = new_id()
    await conn.execute(
        "INSERT INTO app.publication_check_result (id, organization_id, run_id, policy_id,"
        " policy_code, policy_version, target_type, outcome, severity)"
        " SELECT $1, $2, $3, id, code, version, 'request', $4::app.check_outcome,"
        " $5::app.check_severity FROM app.publication_policy"
        " WHERE code = 'integrity.hash' AND organization_id IS NULL",
        result, ORG_A, RUN_A, outcome, severity,
    )  # fmt: skip
    return result


async def test_the_fourteen_global_rules_are_seeded_as_documented(conn: asyncpg.Connection):
    rows = await conn.fetch(
        "SELECT code, version, family, severity::text, rejects_definitively, is_active"
        " FROM app.publication_policy WHERE organization_id IS NULL"
    )

    assert {r["code"]: (r[2], r[3], r[4], r[5]) for r in rows} == RULES
    assert {r["version"] for r in rows} == {1}
    # Only a virus and a sacred knowledge reject for good; nothing was weakened or switched off
    # but the rule of phase 2.
    assert {r["code"] for r in rows if r["rejects_definitively"]} == {
        "security.antivirus",
        "consent.sacred",
    }


async def test_every_organisation_reads_the_global_rules_and_writes_only_its_own(
    conn: asyncpg.Connection,
):
    await set_scope(conn, org=ORG_B, user=USERS[ORG_B])
    assert await conn.fetchval("SELECT count(*) FROM app.publication_policy") == 15  # 14 + B's own
    await set_scope(conn, org=ORG_A, user=USER_A)
    assert await conn.fetchval("SELECT count(*) FROM app.publication_policy") == 15  # 14 + A's own

    insert = (
        "INSERT INTO app.publication_policy (id, code, version, organization_id, name_fr, family,"
        " severity) VALUES ($1, $2, $3, $4, 'Règle', 'quality', 'warning')"
    )
    # The seed gives each organisation version 2 of `quality.legibility`; the guard
    # (`trg_publication_policy_guard`, E10.4b) wants a real code, same family, not weaker.
    code = "quality.legibility"
    await _fails(conn, "row-level security", insert, new_id(), code, 9, None)
    await _fails(conn, "row-level security", insert, new_id(), code, 3, ORG_B)
    await conn.execute(insert, new_id(), code, 3, ORG_A)  # an organisation's own rule
    await _fails(conn, "uq_publication_policy_org", insert, new_id(), code, 3, ORG_A)
    await conn.execute(insert, new_id(), code, 4, ORG_A)  # a change is a new version


async def test_a_rule_is_never_updated_or_deleted_and_has_a_known_family(
    conn: asyncpg.Connection,
):
    await _fails(conn, "permission denied", "UPDATE app.publication_policy SET is_active = false")
    await _fails(conn, "permission denied", "DELETE FROM app.publication_policy")
    await _fails(
        conn,
        "policy_family_changed",  # the guard runs before `ck_publication_policy_family`
        "INSERT INTO app.publication_policy (id, code, version, organization_id, name_fr, family,"
        " severity) VALUES ($1, 'quality.legibility', 5, $2, 'Règle', 'unknown', 'warning')",
        new_id(), ORG_A,
    )  # fmt: skip
    await _fails(
        conn,
        "ck_publication_policy_version",
        "INSERT INTO app.publication_policy (id, code, version, organization_id, name_fr, family,"
        " severity) VALUES ($1, 'quality.legibility', 0, $2, 'Règle', 'quality', 'warning')",
        new_id(), ORG_A,
    )  # fmt: skip


async def test_no_publication_table_is_ever_deleted_from(conn: asyncpg.Connection):
    # Except the scope of a draft, replaced in bloc (E10.2a, ADR 0058): its own test is
    # `test_publication_scope_sql.py`.
    for table in (t for t in TABLES if t != "publication_scope_item"):
        await _fails(conn, "permission denied", f"DELETE FROM app.{table}")  # noqa: S608


async def test_a_request_points_at_a_document_of_its_own_organisation(conn: asyncpg.Connection):
    insert = (
        "INSERT INTO app.publication_request (id, organization_id, document_id, requested_by,"
        " public_title, download_terms) VALUES ($1, $2, $3, $4, 'Titre', $5)"
    )
    other = row_id("document", ORG_B)
    await _fails(
        conn, "fk_publication_request_document", insert, new_id(), ORG_A, other, USER_A, "view_only"
    )
    await _fails(
        conn, "ck_publication_request_download_terms", insert, new_id(), ORG_A, DOCUMENT_A,
        USER_A, "anything",
    )  # fmt: skip
    await conn.execute(insert, new_id(), ORG_A, DOCUMENT_A, USER_A, "download_allowed")
    state = await conn.fetchval(
        "SELECT state::text FROM app.publication_request WHERE id = $1", REQUEST_A
    )
    assert state == "draft"  # a request starts as a draft


async def test_a_request_changes_its_state_and_options_only(conn: asyncpg.Connection):
    await conn.execute(
        "UPDATE app.publication_request SET state = 'awaiting_authorization', updated_at = now()"
        " WHERE id = $1",
        REQUEST_A,
    )
    for column in ("document_id", "requested_by", "requested_at"):
        await _fails(
            conn, "permission denied",
            f"UPDATE app.publication_request SET {column} = {column}",  # noqa: S608
        )  # fmt: skip


async def test_a_scope_item_names_exactly_what_its_type_says(conn: asyncpg.Connection):
    insert = (
        "INSERT INTO app.publication_scope_item (id, organization_id, request_id, item_type,"
        " document_id, page_id, block_id) VALUES ($1, $2, $3, $4::app.scope_item_type, $5, $6, $7)"
    )
    page = row_id("sealed_page", ORG_A)  # only archived targets are named (E10.2a)
    block = row_id("text_block", ORG_A)
    for item_type, document, page_id, block_id in (
        ("document", None, None, None),  # a document item needs the document
        ("document", DOCUMENT_A, page, None),  # and nothing else
        ("page", None, None, None),
        ("page", None, page, block),
        ("block", None, None, None),
    ):
        await _fails(
            conn, "ck_scope_item_target", insert, new_id(), ORG_A, REQUEST_A, item_type,
            document, page_id, block_id,
        )  # fmt: skip
    await conn.execute(insert, new_id(), ORG_A, REQUEST_A, "page", None, page, None)
    await conn.execute(insert, new_id(), ORG_A, REQUEST_A, "block", None, None, block)
    # A page of another organisation is no scope of ours (composite foreign key).
    await _fails(
        conn, "fk_publication_scope_item_page", insert, new_id(), ORG_A, REQUEST_A, "page", None,
        row_id("page", ORG_B), None,
    )  # fmt: skip


async def test_an_authorisation_needs_the_declaration_accepted(conn: asyncpg.Connection):
    insert = (
        "INSERT INTO app.publication_authorization (id, organization_id, request_id,"
        " authorized_by, authorized_role, declaration_version, declaration_accepted)"
        " VALUES ($1, $2, $3, $4, $5, '2026-11', $6)"
    )
    await _fails(
        conn, "ck_publication_authorization_accepted", insert, new_id(), ORG_A, REQUEST_A,
        USER_A, "author", False,
    )  # fmt: skip
    await _fails(
        conn, "fk_publication_authorization_authorized_role", insert, new_id(), ORG_A, REQUEST_A,
        USER_A, "nobody", True,
    )  # fmt: skip
    await conn.execute(insert, new_id(), ORG_A, REQUEST_A, USER_A, "author", True)
    await _fails(
        conn, "permission denied", "UPDATE app.publication_authorization SET authorized_by = $1",
        USER_A,
    )  # fmt: skip


async def test_a_run_and_a_result_belong_to_the_organisation_of_their_request(
    conn: asyncpg.Connection,
):
    await _fails(
        conn,
        "fk_publication_check_run_request",
        "INSERT INTO app.publication_check_run (id, organization_id, request_id, engine_version)"
        " VALUES ($1, $2, $3, '1.0.0')",
        new_id(), ORG_A, row_id("publication_request", ORG_B),
    )  # fmt: skip
    await _fails(
        conn,
        "ck_check_result_target_type",
        "INSERT INTO app.publication_check_result (id, organization_id, run_id, policy_id,"
        " policy_code, policy_version, target_type, outcome, severity)"
        " SELECT $1, $2, $3, id, code, version, 'unknown', 'passed', severity"
        " FROM app.publication_policy WHERE code = 'integrity.hash' AND organization_id IS NULL",
        new_id(), ORG_A, RUN_A,
    )  # fmt: skip


async def test_only_an_uncertain_result_can_be_lifted_and_never_in_part(conn: asyncpg.Connection):
    failed = await _result(conn, "failed")
    uncertain = await _result(conn, "uncertain")
    lift = (
        "UPDATE app.publication_check_result SET overridden_by = $2, overridden_at = now(),"
        " override_reason = $3 WHERE id = $1"
    )

    await _fails(conn, "ck_check_override_only_uncertain", lift, failed, USER_A, "raison")
    await _fails(conn, "ck_check_override_fields", lift, uncertain, USER_A, None)
    await _fails(
        conn, "ck_check_override_fields",
        "UPDATE app.publication_check_result SET overridden_by = $2 WHERE id = $1",
        uncertain, USER_A,
    )  # fmt: skip
    await conn.execute(lift, uncertain, USER_A, "Vérifié avec la famille.")


async def test_a_result_keeps_its_outcome_once_written(conn: asyncpg.Connection):
    for column in ("outcome", "severity", "details", "policy_id", "target_id"):
        await _fails(
            conn, "permission denied",
            f"UPDATE app.publication_check_result SET {column} = {column}",  # noqa: S608
        )  # fmt: skip
    await conn.execute(
        "UPDATE app.publication_check_run SET finished_at = now(), overall_outcome = 'passed'"
        " WHERE id = $1",
        RUN_A,
    )
    await _fails(
        conn, "permission denied", "UPDATE app.publication_check_run SET started_at = now()"
    )
