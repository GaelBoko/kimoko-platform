"""Daily verification of the journal chains with a report (E2.2b; INV-6, R20).

Role `app_rw`, real PostgreSQL. Each chain gets a `scheduled` report, completed together with
its `AUDIT_CHAIN_VERIFIED` entry; a broken chain is reported at its `seq` without stopping the
others; a completed report is final.
"""

from __future__ import annotations

from uuid import UUID

import asyncpg
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.admin.api import AuditVerificationService
from kimoko.modules.admin.repositories import verifications
from tests.fixtures.audit import journal
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.core.test_audit_chain import ORG, OTHER_ORG, _fill, _tamper, orgs

pytestmark = pytest.mark.docker

__all__ = ("orgs",)  # fixture shared with the E2.2a tests
VERIFIED = AuditOperation.AUDIT_CHAIN_VERIFIED.value


async def test_every_chain_gets_a_completed_report_and_its_journal_entry(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    orgs: tuple[UUID, UUID],
):
    await _fill(sessions, ORG, 3)
    await _fill(sessions, None, 2)

    reports = await AuditVerificationService(sessions).run_scheduled()

    by_chain = {r.chain_id: r for r in reports}
    assert set(by_chain) == {f"org:{ORG}", f"org:{OTHER_ORG}", "platform"}
    for report in reports:
        assert (report.kind, report.state, report.result) == ("scheduled", "completed", "valid")
        assert report.requested_by is None
        assert report.completed_at is not None
        assert report.broken_seq is None
        assert report.reason is None
    assert (by_chain[f"org:{ORG}"].entries_checked, by_chain[f"org:{ORG}"].last_seq) == (3, 3)
    assert by_chain[f"org:{OTHER_ORG}"].entries_checked == 0  # an empty chain is valid
    assert by_chain["platform"].entries_checked == 2

    for organization_id, chain in ((ORG, f"org:{ORG}"), (None, "platform")):
        last = (await journal(kimoko_postgres_at_head, organization_id))[-1]
        assert last.operation == VERIFIED
        assert last.details["verification_id"] == str(by_chain[chain].id)
        assert last.details["result"] == "valid"


async def test_a_broken_chain_is_reported_and_the_others_still_verified(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    orgs: tuple[UUID, UUID],
):
    await _fill(sessions, ORG, 4)
    await _fill(sessions, OTHER_ORG, 2)
    await _tamper(
        kimoko_postgres_at_head,
        ORG,
        "UPDATE app.audit_log SET details = '{\"n\": 99}' WHERE seq = 3",
    )

    reports = {r.chain_id: r for r in await AuditVerificationService(sessions).run_scheduled()}

    broken = reports[f"org:{ORG}"]
    assert (broken.result, broken.broken_seq, broken.reason) == (
        "broken",
        3,
        "entry_hash_mismatch",
    )
    assert (broken.entries_checked, broken.last_seq) == (2, 2)
    assert reports[f"org:{OTHER_ORG}"].result == "valid"
    assert reports["platform"].result == "valid"


async def test_a_report_is_read_in_its_chain_only(
    sessions: async_sessionmaker[AsyncSession], orgs: tuple[UUID, UUID]
):
    reports = {r.chain_id: r for r in await AuditVerificationService(sessions).run_scheduled()}
    mine, platform = reports[f"org:{ORG}"], reports["platform"]

    async with UnitOfWork(sessions, DbScope.for_organization(ORG)) as uow:
        assert await verifications.get(uow.session, mine.id, ORG) == mine
        assert await verifications.get(uow.session, platform.id, None) is None
        assert await verifications.get(uow.session, reports[f"org:{OTHER_ORG}"].id, ORG) is None
    async with UnitOfWork(sessions, DbScope.for_organization(OTHER_ORG)) as uow:
        assert await verifications.get(uow.session, mine.id, ORG) is None  # RLS
    async with UnitOfWork(sessions, DbScope.for_platform()) as uow:
        assert await verifications.get(uow.session, platform.id, None) == platform
        assert await verifications.get(uow.session, mine.id, ORG) is None


async def test_a_completed_report_is_final_for_app_rw(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    orgs: tuple[UUID, UUID],
):
    reports = {r.chain_id: r for r in await AuditVerificationService(sessions).run_scheduled()}
    report = reports[f"org:{ORG}"]
    pg = kimoko_postgres_at_head
    conn = await asyncpg.connect(pg.dsn("app_rw", "kimoko_private"))
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG))
            with pytest.raises(asyncpg.RaiseError, match="audit_verification_final"):
                await conn.execute(
                    "UPDATE app.audit_verification SET result = 'broken', broken_seq = 1,"
                    " reason = 'seq_gap' WHERE id = $1",
                    report.id,
                )
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG))
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await conn.execute("DELETE FROM app.audit_verification WHERE id = $1", report.id)
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG))
            with pytest.raises(asyncpg.InsufficientPrivilegeError):  # not a result column
                await conn.execute(
                    "UPDATE app.audit_verification SET requested_at = now() WHERE id = $1",
                    report.id,
                )
    finally:
        await conn.close()
