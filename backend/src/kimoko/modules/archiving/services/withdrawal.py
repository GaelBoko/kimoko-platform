"""`PageWithdrawalService`: ask, approve and cancel the withdrawal of an archived page (H-02;
DOMAIN_MODEL.md §5.10; API_SPECIFICATION.md §8.4, §9.13; E12.4a, ADR 0088).

Execution (E12.4b, ADR 0089): the second approval executes the request in its own transaction.
The page moves `archived -> withdrawn` (the only write ever made to an archived page, INV-1; its
number stays reserved, INV-2; `trg_page_withdrawn_approved` refuses it without both approvals),
`executed_at` is set, `PAGE_WITHDRAWN` is journaled and `PageWithdrawn` goes to the outbox. The
response is `executed`. Nothing is written to `block`; the content stays, in quarantine.

- Ask: the page is read with the caller's rights (`404`), `page.withdraw.request` is decided on
  its document (`404`), the page is `archived` (`409 PAGE_NOT_ARCHIVED`), one open request per page
  (`409 WITHDRAWAL_ALREADY_OPEN`). The document then the page are locked, as when a page is
  archived.
- Read: the approvers (`page.withdraw.approve`) see every request of the organisation, the
  requester their own; anyone else gets a `404` and an empty list (INV-4, in the `WHERE`).
- Approve: `page.withdraw.approve`, then the seat (`domain.withdrawal.choose_seat`, decision B).
- Cancel: the requester or the administrator, until the execution.

Journal (identifiers, codes and flags only, never the texts): `PAGE_WITHDRAWAL_REQUESTED`,
`PAGE_WITHDRAWAL_APPROVED` (seat, `requester_approved`), `PAGE_WITHDRAWN`,
`PAGE_WITHDRAWAL_CANCELLED`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.events import Outbox
from kimoko.core.idempotency import CommitHook
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.archiving.domain.withdrawal import (
    Approval,
    Seat,
    WithdrawalReason,
    WithdrawalState,
    WithdrawalStatus,
    choose_seat,
    require_cancellable,
    validate_request,
)
from kimoko.modules.archiving.events import PageWithdrawn
from kimoko.modules.archiving.policies import WithdrawalTarget
from kimoko.modules.archiving.repositories import withdrawals
from kimoko.modules.archiving.repositories.withdrawals import WithdrawalRow
from kimoko.modules.documents.api import mark_page_withdrawn, read_withdrawal_subject
from kimoko.modules.identity.api import role_holders

__all__ = ["PageWithdrawalService", "WithdrawalPage", "WithdrawalView"]

_ADMIN = "org_admin"


@dataclass(frozen=True, slots=True)
class WithdrawalView:
    id: UUID
    page_id: UUID
    state: WithdrawalState
    reason_code: str
    reason_text: str
    public_notice: str
    crypto_shred: bool
    requested_by: UUID
    requested_at: datetime
    approvals: dict[Seat, Approval | None]
    executed_at: datetime | None
    cancelled_at: datetime | None
    can_approve: bool
    can_cancel: bool


@dataclass(frozen=True, slots=True)
class WithdrawalPage:
    items: list[WithdrawalView]
    next_cursor: str | None


def _status(row: WithdrawalRow) -> WithdrawalStatus:
    def approval(user: UUID | None, at: datetime | None) -> Approval | None:
        return None if user is None or at is None else Approval(user, at)

    return WithdrawalStatus(
        requested_by=row.requested_by,
        approvals={
            Seat.ORG_ADMIN: approval(row.approved_by_admin, row.approved_by_admin_at),
            Seat.ARCHIVIST: approval(row.approved_by_archivist, row.approved_by_archivist_at),
        },
        executed_at=row.executed_at,
        cancelled_at=row.cancelled_at,
    )


def _member(policy: AccessPolicy) -> tuple[UUID, UUID]:
    organization_id, user_id = policy.context.organization_id, policy.context.user_id
    if organization_id is None or user_id is None:
        raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
    return organization_id, user_id


def _is_approver(policy: AccessPolicy, organization_id: UUID) -> bool:
    """Approvers read every request; the second factor of their role is required then (SEC-01)."""
    target = WithdrawalTarget(organization_id)
    if not policy.can(Permission.PAGE_WITHDRAW_APPROVE, target):
        return False
    policy.require(Permission.PAGE_WITHDRAW_APPROVE, target)  # `MFA_REQUIRED` without it
    return True


def _view(
    row: WithdrawalRow, policy: AccessPolicy, user_id: UUID, approver: bool
) -> WithdrawalView:
    status = _status(row)
    state = status.state
    open_ = state in (WithdrawalState.AWAITING_APPROVALS, WithdrawalState.APPROVED)
    return WithdrawalView(
        id=row.id,
        page_id=row.page_id,
        state=state,
        reason_code=row.reason_code,
        reason_text=row.reason_text,
        public_notice=row.public_notice,
        crypto_shred=row.crypto_shred,
        requested_by=row.requested_by,
        requested_at=row.requested_at,
        approvals=dict(status.approvals),
        executed_at=row.executed_at,
        cancelled_at=row.cancelled_at,
        can_approve=approver
        and state is WithdrawalState.AWAITING_APPROVALS
        and user_id not in {status.approver(seat) for seat in Seat},
        can_cancel=open_ and (user_id == row.requested_by or _ADMIN in policy.context.roles),
    )


async def _reread(uow: UnitOfWork, organization_id: UUID, withdrawal_id: UUID) -> WithdrawalRow:
    """The row just written, in the same transaction."""
    row = await withdrawals.read(uow.session, organization_id, withdrawal_id)
    if row is None:  # pragma: no cover - written above under the same lock
        raise NotFoundError()
    return row


class PageWithdrawalService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        cursors: CursorCodec | None = None,
        outbox: Outbox | None = None,
    ) -> None:
        self._sessions = sessions
        self._cursors = cursors
        self._outbox = outbox or Outbox()

    async def request(
        self,
        policy: AccessPolicy,
        page_id: UUID,
        *,
        reason_code: WithdrawalReason,
        reason_text: str,
        public_notice: str,
        crypto_shred: bool,
        on_commit: CommitHook[WithdrawalView] | None = None,
    ) -> WithdrawalView:
        organization_id, user_id = _member(policy)
        reason, notice = validate_request(
            reason_code, reason_text, public_notice, crypto_shred=crypto_shred
        )
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            subject = await read_withdrawal_subject(uow, policy, page_id, lock=True)
            policy.require(Permission.PAGE_WITHDRAW_REQUEST, subject.target)
            if subject.state != "archived":
                raise KimokoError(ErrorCode.PAGE_NOT_ARCHIVED)  # H-02: archived pages only
            withdrawal_id, now = ids.new_id(), clock.now()
            await withdrawals.insert(
                uow.session,
                id=withdrawal_id,
                organization_id=organization_id,
                page_id=page_id,
                reason_code=reason_code.value,
                reason_text=reason,
                public_notice=notice,
                crypto_shred=crypto_shred,
                requested_by=user_id,
                at=now,
            )
            await AuditLog().append(
                uow,
                AuditActor.of(policy.context),
                AuditOperation.PAGE_WITHDRAWAL_REQUESTED,
                "page_withdrawal",
                withdrawal_id,
                {
                    "page_id": str(page_id),
                    "document_id": str(subject.document_id),
                    "reason_code": reason_code.value,
                    "crypto_shred": crypto_shred,
                },
            )
            row = await _reread(uow, organization_id, withdrawal_id)
            view = _view(row, policy, user_id, _is_approver(policy, organization_id))
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def get(self, policy: AccessPolicy, withdrawal_id: UUID) -> WithdrawalView:
        organization_id, user_id = _member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            approver = _is_approver(policy, organization_id)
            row = await self._visible(uow, organization_id, user_id, withdrawal_id, approver)
            return _view(row, policy, user_id, approver)

    async def list(
        self, policy: AccessPolicy, *, state: str | None, limit: int, cursor: str | None
    ) -> WithdrawalPage:
        """Newest first: every request for an approver, the caller's own otherwise."""
        assert self._cursors is not None  # the router builds the service with its codec
        organization_id, user_id = _member(policy)
        approver = _is_approver(policy, organization_id)
        scope = query_scope(
            "withdrawal-requests",
            org=str(organization_id),
            user=str(user_id),
            all=approver,
            state=state,
        )
        after = None
        if cursor is not None:
            try:
                marker, row_id = self._cursors.decode(cursor, scope=scope).after
                after = (datetime.fromisoformat(str(marker)), UUID(str(row_id)))
            except ValueError:
                raise KimokoError(ErrorCode.INVALID_CURSOR) from None
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            rows = await withdrawals.read_many(
                uow.session,
                organization_id,
                requested_by=None if approver else user_id,
                state=state,
                after=after,
                limit=limit + 1,
            )
        items, more = rows[:limit], len(rows) > limit
        next_cursor = None
        if more:
            last = items[-1]
            position = CursorPosition(scope, (last.requested_at.isoformat(), str(last.id)))
            next_cursor = self._cursors.encode(position)
        return WithdrawalPage([_view(r, policy, user_id, approver) for r in items], next_cursor)

    async def approve(
        self,
        policy: AccessPolicy,
        withdrawal_id: UUID,
        *,
        on_commit: CommitHook[WithdrawalView] | None = None,
    ) -> WithdrawalView:
        organization_id, user_id = _member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            approver = _is_approver(policy, organization_id)
            row = await self._visible(
                uow, organization_id, user_id, withdrawal_id, approver, lock=True
            )
            policy.require(Permission.PAGE_WITHDRAW_APPROVE, WithdrawalTarget(organization_id))
            holders = {seat: await role_holders(uow, organization_id, seat.value) for seat in Seat}
            choice = choose_seat(_status(row), user_id, policy.context.roles, other_holders=holders)
            await withdrawals.approve(
                uow.session,
                organization_id,
                withdrawal_id,
                seat=choice.seat.value,
                user_id=user_id,
                at=clock.now(),
            )
            row = await _reread(uow, organization_id, withdrawal_id)
            state = _status(row).state
            await AuditLog().append(
                uow,
                AuditActor.of(policy.context),
                AuditOperation.PAGE_WITHDRAWAL_APPROVED,
                "page_withdrawal",
                withdrawal_id,
                {
                    "page_id": str(row.page_id),
                    "seat": choice.seat.value,
                    "requester_approved": choice.requester_approved,
                    "state": state.value,
                },
            )
            if state is WithdrawalState.APPROVED:  # the second approval executes (E12.4b)
                await self._execute(uow, policy, organization_id, row)
                row = await _reread(uow, organization_id, withdrawal_id)
            view = _view(row, policy, user_id, approver)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def cancel(
        self,
        policy: AccessPolicy,
        withdrawal_id: UUID,
        *,
        on_commit: CommitHook[WithdrawalView] | None = None,
    ) -> WithdrawalView:
        organization_id, user_id = _member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            approver = _is_approver(policy, organization_id)
            row = await self._visible(
                uow, organization_id, user_id, withdrawal_id, approver, lock=True
            )
            if user_id != row.requested_by and _ADMIN not in policy.context.roles:
                raise KimokoError(ErrorCode.FORBIDDEN_ACTION)  # the requester or the administrator
            if require_cancellable(_status(row)):
                await withdrawals.cancel(
                    uow.session, organization_id, withdrawal_id, at=clock.now()
                )
                await AuditLog().append(
                    uow,
                    AuditActor.of(policy.context),
                    AuditOperation.PAGE_WITHDRAWAL_CANCELLED,
                    "page_withdrawal",
                    withdrawal_id,
                    {"page_id": str(row.page_id)},
                )
                row = await _reread(uow, organization_id, withdrawal_id)
            view = _view(row, policy, user_id, approver)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def _execute(
        self, uow: UnitOfWork, policy: AccessPolicy, organization_id: UUID, row: WithdrawalRow
    ) -> None:
        """`archived -> withdrawn`, `executed_at`, `PAGE_WITHDRAWN`, `PageWithdrawn`: one
        transaction, the one of the second approval (H-02, INV-6)."""
        actor = AuditActor.of(policy.context)
        document_id = await mark_page_withdrawn(uow, organization_id, row.page_id)
        await withdrawals.execute(uow.session, organization_id, row.id, at=clock.now())
        await AuditLog().append(
            uow,
            actor,
            AuditOperation.PAGE_WITHDRAWN,
            "page",
            row.page_id,
            {
                "withdrawal_id": str(row.id),
                "document_id": str(document_id),
                "reason_code": row.reason_code,
                "crypto_shred": row.crypto_shred,
            },
        )
        await self._outbox.add(
            uow,
            actor,
            PageWithdrawn(
                page_id=row.page_id,
                document_id=document_id,
                withdrawal_id=row.id,
                reason_code=row.reason_code,
                crypto_shred=row.crypto_shred,
            ),
        )

    @staticmethod
    async def _visible(
        uow: UnitOfWork,
        organization_id: UUID,
        user_id: UUID,
        withdrawal_id: UUID,
        approver: bool,
        *,
        lock: bool = False,
    ) -> WithdrawalRow:
        """The request, for its approvers and its requester; `404` for anyone else (INV-5)."""
        row = await withdrawals.read(uow.session, organization_id, withdrawal_id, lock=lock)
        if row is None or not (approver or row.requested_by == user_id):
            raise NotFoundError()
        return row
