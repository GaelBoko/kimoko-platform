"""Fixtures of the tests that go through `identity` services: real PostgreSQL, role `app_rw`.

Services commit, so the rows a test creates are removed by `app_owner` afterwards: the database
is shared with the other tests.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import create_engine, session_factory
from tests.fixtures.postgres import KimokoPostgres

MAIN_ORG = UUID("0193a1b2-0000-7000-8000-0000000002a1")


async def owner_connection(pg: KimokoPostgres) -> asyncpg.Connection:
    return await asyncpg.connect(pg.dsn("app_owner", "kimoko_private"))


async def _clean(pg: KimokoPostgres) -> None:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            # Throwaway test database only: the journal is append-only for its owner too (INV-6),
            # so teardown lifts the trigger inside this transaction, as the E2 demonstration
            # does to simulate tampering. Never done outside tests.
            await conn.execute("ALTER TABLE app.audit_log DISABLE TRIGGER trg_a_append_only")
            # Fixity checks are append-only too (E3.6), and reference the files truncated below.
            await conn.execute(
                "ALTER TABLE app.fixity_check DISABLE TRIGGER trg_a_append_only_truncate"
            )
            await conn.execute(
                "ALTER TABLE app.status_change DISABLE TRIGGER trg_a_append_only_truncate"
            )
            # Seals are append-only and keys are never deleted (E5.4a): same teardown exception.
            await conn.execute(
                "ALTER TABLE app.page_seal DISABLE TRIGGER trg_a_append_only_truncate"
            )
            # The publication history is append-only (E11.2a, R17): same teardown exception.
            await conn.execute(
                "ALTER TABLE app.publication_history DISABLE TRIGGER trg_a_append_only_truncate"
            )
            await conn.execute(
                "ALTER TABLE app.page_key DISABLE TRIGGER trg_a_page_key_no_delete_truncate"
            )
            # A withdrawal request is kept for ever (E12.4a): only the reset empties it.
            await conn.execute(
                "ALTER TABLE app.page_withdrawal"
                " DISABLE TRIGGER trg_a_page_withdrawal_no_delete_truncate"
            )
            # An export is never deleted either (E13.4a): same teardown exception.
            await conn.execute(
                "ALTER TABLE app.document_export"
                " DISABLE TRIGGER trg_a_document_export_no_delete_truncate"
            )
            # Same for the invitations still valid or accepted (E2.4b): the purge keeps them.
            await conn.execute(
                "ALTER TABLE app.invitation DISABLE TRIGGER trg_invitation_purge_only"
            )
            # Jobs deferred by the dispatcher (E2.3b); periodic defers reference them.
            await conn.execute("DELETE FROM procrastinate.procrastinate_periodic_defers")
            await conn.execute("DELETE FROM procrastinate.procrastinate_jobs")
            await conn.execute("DELETE FROM procrastinate.procrastinate_workers")
            # A pending event cannot be deleted (DB-21): mark them dispatched first.
            await conn.execute(
                "UPDATE app.outbox_event SET dispatched_at = now() WHERE dispatched_at IS NULL"
            )
            await conn.execute("DELETE FROM app.outbox_event")
            await conn.execute("DELETE FROM app.processed_event")
            # RLS lets nobody delete a recent key (E2.5); TRUNCATE is not subject to it.
            await conn.execute("TRUNCATE app.idempotency_key")
            # Unread or recent notifications refuse DELETE (E2.6); TRUNCATE fires no row trigger.
            await conn.execute("TRUNCATE app.notification")
            # No DELETE on a file record (E3.1).
            await conn.execute(
                "TRUNCATE app.document_export, app.page_withdrawal,"  # E13.4a, E12.4a
                " app.publication_report,"  # E12.2a
                " app.publication_history, app.public_representation,"  # E11.2a
                " app.publication_page, app.publication,"
                " app.publication_check_result, app.publication_check_run,"  # E10.1
                " app.publication_authorization, app.publication_scope_item,"
                " app.publication_request,"
                " app.import_page_preview, app.imported_file,"  # E7.1
                " app.block_derivative, app.page_text, app.page_seal, app.page_key,"
                " app.consent, app.status_change, app.block_source, app.source,"
                " app.block, app.page, app.document_member, app.document,"
                " app.fixity_check, app.upload, app.organization_key, app.file_object"
            )
            await conn.execute("SELECT set_config('app.platform_scope', 'on', true)")
            await conn.execute("DELETE FROM app.audit_log")  # the `platform` chain
            await conn.execute("DELETE FROM app.audit_verification")
            await conn.execute("SELECT set_config('app.platform_scope', '', true)")
            # FORCE ROW LEVEL SECURITY applies to the owner too: one organization at a time.
            for (org,) in await conn.fetch("SELECT id FROM app.organization"):
                await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
                await conn.execute("DELETE FROM app.audit_log")
                await conn.execute("DELETE FROM app.audit_verification")
                await conn.execute("DELETE FROM app.invitation")
                await conn.execute("DELETE FROM app.membership_role")
                await conn.execute("DELETE FROM app.membership")
                await conn.execute("DELETE FROM app.processing_register")
                # The rules of the organisation only: the global rules are the migration's.
                await conn.execute("DELETE FROM app.publication_policy")
            await conn.execute("DELETE FROM app.platform_role")
            await conn.execute("DELETE FROM app.app_user")
            await conn.execute("DELETE FROM app.organization")
            await conn.execute(
                "ALTER TABLE app.fixity_check ENABLE TRIGGER trg_a_append_only_truncate"
            )
            await conn.execute(
                "ALTER TABLE app.status_change ENABLE TRIGGER trg_a_append_only_truncate"
            )
            await conn.execute(
                "ALTER TABLE app.page_seal ENABLE TRIGGER trg_a_append_only_truncate"
            )
            await conn.execute(
                "ALTER TABLE app.publication_history ENABLE TRIGGER trg_a_append_only_truncate"
            )
            await conn.execute(
                "ALTER TABLE app.page_key ENABLE TRIGGER trg_a_page_key_no_delete_truncate"
            )
            await conn.execute(
                "ALTER TABLE app.page_withdrawal"
                " ENABLE TRIGGER trg_a_page_withdrawal_no_delete_truncate"
            )
            await conn.execute(
                "ALTER TABLE app.document_export"
                " ENABLE TRIGGER trg_a_document_export_no_delete_truncate"
            )
            await conn.execute("ALTER TABLE app.audit_log ENABLE TRIGGER trg_a_append_only")
            await conn.execute(
                "ALTER TABLE app.invitation ENABLE TRIGGER trg_invitation_purge_only"
            )
    finally:
        await conn.close()


@pytest.fixture
async def sessions(
    kimoko_postgres_at_head: KimokoPostgres,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    pg = kimoko_postgres_at_head
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=5,
    )
    try:
        yield session_factory(engine)
    finally:
        await engine.dispose()
        await _clean(pg)


@pytest.fixture
async def main_org(
    kimoko_postgres_at_head: KimokoPostgres, sessions: async_sessionmaker[AsyncSession]
) -> UUID:
    conn = await owner_connection(kimoko_postgres_at_head)
    try:
        await conn.execute(
            "INSERT INTO app.organization (id, slug, name, is_main, hosting_country)"
            " VALUES ($1, 'plateforme', 'Organisation principale', true, 'CG')",
            MAIN_ORG,
        )
    finally:
        await conn.close()
    return MAIN_ORG
