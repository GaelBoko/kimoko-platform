"""Verification of the journal chains with a consultable report (E2.2b; INV-6, R20).

A verification of one chain is a row of `audit_verification`, created `pending` in its own
transaction (visible at once), then completed in a second one that recomputes the chain
(`AuditChainVerifier.read`), records the result and appends `AUDIT_CHAIN_VERIFIED` to the chain:
the report and its journal entry commit together, or neither does.

`run_scheduled` is the daily task `audit.verify_chain` (DEPLOYMENT.md §19): every organisation,
one transaction each (DATABASE_DESIGN.md §4.5), then the `platform` chain. Not an HTTP use case:
no permission check here, the caller is a system task. A broken chain is logged at `error` level
(`audit_chain_broken`), with identifiers and `seq` only; the critical alert (DEPLOYMENT.md §17.3)
comes with the supervision of E2.7/E13.
"""

from __future__ import annotations

from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, ids
from kimoko.core.audit import AuditChainVerifier, verification_scope
from kimoko.core.db import UnitOfWork
from kimoko.modules.admin.repositories import verifications
from kimoko.modules.admin.repositories.verifications import SCHEDULED, VerificationRecord
from kimoko.modules.identity.api import OrganizationDirectory

_log = structlog.get_logger(__name__)


class AuditVerificationError(RuntimeError):
    """At least one chain could not be verified (the others were): the task fails, visibly."""


class AuditVerificationService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        verifier: AuditChainVerifier | None = None,
    ) -> None:
        self._sessions = sessions
        self._verifier = verifier or AuditChainVerifier(sessions)

    async def run_scheduled(self) -> list[VerificationRecord]:
        """Verify every chain; one failure does not stop the others, but fails the run."""
        targets: list[UUID | None] = [
            o.id for o in await OrganizationDirectory(self._sessions).all()
        ]
        targets.append(None)
        reports: list[VerificationRecord] = []
        failed = 0
        for organization_id in targets:
            try:
                reports.append(await self._verify_scheduled(organization_id))
            except Exception:
                failed += 1
                _log.exception("audit_verify_failed", organization_id=organization_id)
        if failed:
            raise AuditVerificationError(f"{failed} chain(s) could not be verified")
        return reports

    async def _verify_scheduled(self, organization_id: UUID | None) -> VerificationRecord:
        scope = verification_scope(organization_id)
        async with UnitOfWork(self._sessions, scope) as uow:
            pending = await verifications.create(
                uow.session,
                verification_id=ids.new_id(),
                organization_id=organization_id,
                kind=SCHEDULED,
                requested_by=None,
                requested_at=clock.now(),
            )
        async with UnitOfWork(self._sessions, scope) as uow:
            return await self.complete(uow, pending.id, organization_id)

    async def complete(
        self, uow: UnitOfWork, verification_id: UUID, organization_id: UUID | None
    ) -> VerificationRecord:
        """Recompute the chain and complete the pending report, in the transaction of `uow`."""
        result = await self._verifier.read(uow, organization_id)
        report = await verifications.complete(uow.session, verification_id, result, clock.now())
        if report is None:
            raise AuditVerificationError(f"report {verification_id} is not pending in its chain")
        await self._verifier.journal(uow, result, verification_id)
        if result.valid:
            _log.info(
                "audit_chain_verified",
                chain_id=result.chain_id,
                verification_id=str(verification_id),
                entries_checked=result.entries_checked,
            )
        else:
            _log.error(
                "audit_chain_broken",
                chain_id=result.chain_id,
                verification_id=str(verification_id),
                broken_seq=result.broken_seq,
                reason=None if result.reason is None else result.reason.value,
            )
        return report
