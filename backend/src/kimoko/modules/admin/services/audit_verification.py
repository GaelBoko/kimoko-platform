"""Verification of the journal chains with a consultable report (E2.2b; INV-6, R20).

A verification of one chain is a row of `audit_verification`, created `pending`, then completed
by `complete_report` in the transaction that recomputes the chain (`core.audit.read_chain`),
records the result and appends `AUDIT_CHAIN_VERIFIED` to the chain: the report and its journal
entry commit together, or neither does.

- `request` (`POST /audit:verify`, `POST /platform/audit:verify`): `audit.verify` on the chain
  of the context (org_admin: the active organisation; platform_operator: `platform`), then the
  `on_demand` report and the event `AuditVerificationRequested` in one transaction. The handler
  `admin.on_audit_verification_requested` completes it later (202, never a long request).
  `on_commit` (E2.5) runs in that transaction too: the router stores there the response of an
  `Idempotency-Key` request (`core.idempotency.IdempotentResponse`).
- `get` (`GET /audit/verifications/{id}` and `/platform/...`): same permission first, then the
  report of the context's chain only; any other is `404` (INV-5).
- `run_scheduled`: the daily task `audit.verify_chain` (DEPLOYMENT.md §19), every organisation
  (one transaction each, DATABASE_DESIGN.md §4.5) then `platform`; a system task, so no
  permission check.

No journal entry for the request itself: no such operation in the catalogue (DOMAIN_MODEL.md
§12); the requester is kept on the report, the result is journalled. A broken chain is logged
at `error` level (`audit_chain_broken`), identifiers and `seq` only; the critical alert
(DEPLOYMENT.md §17.3) comes with the supervision of E2.7/E13.
"""

from __future__ import annotations

from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, ids
from kimoko.core.audit import (
    AuditActor,
    AuditLog,
    journal_verification,
    read_chain,
    verification_scope,
)
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import NotFoundError
from kimoko.core.events import Outbox
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.admin.domain.chains import AuditChain
from kimoko.modules.admin.events import AuditVerificationRequested
from kimoko.modules.admin.repositories import verifications
from kimoko.modules.admin.repositories.verifications import (
    ON_DEMAND,
    SCHEDULED,
    VerificationRecord,
)
from kimoko.modules.identity.api import OrganizationDirectory

_log = structlog.get_logger(__name__)


class AuditVerificationError(RuntimeError):
    """A chain could not be verified, or a report is not pending: the job fails, visibly."""


class AuditVerificationService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        audit: AuditLog | None = None,
        outbox: Outbox | None = None,
    ) -> None:
        self._sessions = sessions
        self._audit = audit or AuditLog()
        self._outbox = outbox or Outbox()

    async def request(
        self, policy: AccessPolicy, *, on_commit: CommitHook[VerificationRecord] | None = None
    ) -> VerificationRecord:
        context = policy.context
        policy.require(Permission.AUDIT_VERIFY, AuditChain(context.organization_id))
        async with UnitOfWork(self._sessions, context.db_scope()) as uow:
            report = await verifications.create(
                uow.session,
                verification_id=ids.new_id(),
                organization_id=context.organization_id,
                kind=ON_DEMAND,
                requested_by=context.user_id,
                requested_at=clock.now(),
            )
            await self._outbox.add(
                uow, AuditActor.of(context), AuditVerificationRequested(verification_id=report.id)
            )
            if on_commit is not None:
                await on_commit(uow, report)
        return report

    async def get(self, policy: AccessPolicy, verification_id: UUID) -> VerificationRecord:
        context = policy.context
        policy.require(Permission.AUDIT_VERIFY, AuditChain(context.organization_id))
        async with UnitOfWork(self._sessions, context.db_scope()) as uow:
            report = await verifications.get(uow.session, verification_id, context.organization_id)
        if report is None:
            raise NotFoundError()
        return report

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
            return await complete_report(uow, pending.id, organization_id, audit=self._audit)


async def complete_report(
    uow: UnitOfWork,
    verification_id: UUID,
    organization_id: UUID | None,
    *,
    audit: AuditLog | None = None,
) -> VerificationRecord:
    """Recompute the chain and complete the pending report, in the transaction of `uow`."""
    result = await read_chain(uow, organization_id)
    report = await verifications.complete(uow.session, verification_id, result, clock.now())
    if report is None:
        raise AuditVerificationError(f"report {verification_id} is not pending in its chain")
    await journal_verification(uow, result, verification_id, audit=audit)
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
