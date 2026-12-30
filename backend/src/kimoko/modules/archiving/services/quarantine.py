"""The executed withdrawal of a page, for `documents` (port `PageWithdrawals`; H-02, E12.4b3).

The content of a withdrawn page is in quarantine: only the two approvers of its request read it
(`page.quarantine.read`, grant `request_approver`), while they still hold their role; anyone who
reads the page sees its public notice only. Who approved is read here, never shown. Once the key
of the page is erased (E12.4c, ADR 0091), the quarantine is closed to everyone: the archived files
cannot be opened, and the rest of the page is not shown either (`content_erased`).
"""

from __future__ import annotations

from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.archiving.policies import QuarantineTarget
from kimoko.modules.archiving.repositories import withdrawals
from kimoko.modules.documents.api import PageWithdrawal
from kimoko.modules.storage.api import page_key_shredded

__all__ = ["RecordedWithdrawals"]


class RecordedWithdrawals:
    async def read(
        self, uow: UnitOfWork, policy: AccessPolicy, organization_id: UUID, page_id: UUID
    ) -> PageWithdrawal | None:
        row = await withdrawals.executed_of_page(uow.session, organization_id, page_id)
        if row is None or row.executed_at is None:
            return None
        approvers = frozenset(
            a for a in (row.approved_by_admin, row.approved_by_archivist) if a is not None
        )
        target = QuarantineTarget(organization_id, approvers)
        erased = await page_key_shredded(uow, organization_id, page_id)
        readable = not erased and policy.can(Permission.PAGE_QUARANTINE_READ, target)
        if readable:
            # `can` ignores the second factor: an approver without it is asked for it
            # (`MFA_REQUIRED`, SEC-01) rather than shown the content (fail closed).
            policy.require(Permission.PAGE_QUARANTINE_READ, target)
        return PageWithdrawal(row.id, row.executed_at, row.public_notice, readable, erased)
