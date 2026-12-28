"""The request to withdraw an archived page (H-02; DOMAIN_MODEL.md §5.10, DOM-14; E12.4a, ADR 0088).

Pure rules, no I/O. A request is asked by a member who holds `page.withdraw.request`, then
approved by two distinct people, one per seat: the administrator of the organisation and the
archivist. H-02 also names a data protection officer; no such role exists, so the two seats of the
pack's tables and matrix stand (divergence noted in ADR 0088).

States, read from the dates (the table has no state column):

    awaiting_approvals --(both seats)--> approved --(E12.4b)--> executed
            |                               |
            +-----------> cancelled <-------+

Decision B (Gael, 28/12/2026): the requester may fill a seat only when nobody else in the
organisation could (no other active holder of that seat's role, the approver of the other seat
aside); the approval then says so (`requester_approved`).
"""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final
from uuid import UUID

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

__all__ = [
    "NOTICE_MAX",
    "NOTICE_MIN",
    "OPEN_STATES",
    "REASON_MAX",
    "REASON_MIN",
    "SHREDDABLE_REASONS",
    "Approval",
    "Seat",
    "SeatChoice",
    "WithdrawalReason",
    "WithdrawalState",
    "WithdrawalStatus",
    "choose_seat",
    "require_cancellable",
    "validate_request",
]

REASON_MIN: Final = 10
REASON_MAX: Final = 2000
NOTICE_MIN: Final = 10
NOTICE_MAX: Final = 500


class WithdrawalReason(StrEnum):
    LEGAL_OBLIGATION = "legal_obligation"
    PERSONAL_DATA = "personal_data"
    SACRED_KNOWLEDGE = "sacred_knowledge"


# DB-15: crypto-shredding only for a legal obligation or personal data
# (`ck_withdrawal_shred_reason`).
SHREDDABLE_REASONS: Final = frozenset(
    {WithdrawalReason.LEGAL_OBLIGATION, WithdrawalReason.PERSONAL_DATA}
)


class Seat(StrEnum):
    """A place of approval, named after the role that fills it."""

    ORG_ADMIN = "org_admin"
    ARCHIVIST = "archivist"


class WithdrawalState(StrEnum):
    AWAITING_APPROVALS = "awaiting_approvals"
    APPROVED = "approved"  # both seats filled, executed by E12.4b
    EXECUTED = "executed"
    CANCELLED = "cancelled"


OPEN_STATES: Final = frozenset({WithdrawalState.AWAITING_APPROVALS, WithdrawalState.APPROVED})


@dataclass(frozen=True, slots=True)
class Approval:
    user_id: UUID
    at: datetime


@dataclass(frozen=True, slots=True)
class WithdrawalStatus:
    requested_by: UUID
    approvals: Mapping[Seat, Approval | None]
    executed_at: datetime | None
    cancelled_at: datetime | None

    @property
    def state(self) -> WithdrawalState:
        if self.executed_at is not None:
            return WithdrawalState.EXECUTED
        if self.cancelled_at is not None:
            return WithdrawalState.CANCELLED
        if all(self.approvals.get(seat) is not None for seat in Seat):
            return WithdrawalState.APPROVED
        return WithdrawalState.AWAITING_APPROVALS

    def approver(self, seat: Seat) -> UUID | None:
        approval = self.approvals.get(seat)
        return None if approval is None else approval.user_id


@dataclass(frozen=True, slots=True)
class SeatChoice:
    seat: Seat
    requester_approved: bool


def _invalid() -> KimokoError:
    return KimokoError(ErrorCode.WITHDRAWAL_APPROVAL_INVALID)


def validate_request(
    reason_code: WithdrawalReason, reason_text: str, public_notice: str, *, crypto_shred: bool
) -> tuple[str, str]:
    """The trimmed texts, or `422 VALIDATION_ERROR` with every faulty field."""
    reason, notice = reason_text.strip(), public_notice.strip()
    errors: list[FieldError] = []
    if not REASON_MIN <= len(reason) <= REASON_MAX:
        errors.append(FieldError("reason_text", "LENGTH", "length"))
    if not NOTICE_MIN <= len(notice) <= NOTICE_MAX:
        errors.append(FieldError("public_notice", "LENGTH", "length"))
    if crypto_shred and reason_code not in SHREDDABLE_REASONS:
        errors.append(FieldError("crypto_shred", "NOT_ALLOWED", "not_allowed"))  # DB-15
    if errors:
        raise KimokoError(ErrorCode.VALIDATION_ERROR, field_errors=errors)
    return reason, notice


def choose_seat(
    status: WithdrawalStatus,
    user_id: UUID,
    roles: AbstractSet[str],
    *,
    other_holders: Mapping[Seat, AbstractSet[UUID]],
) -> SeatChoice:
    """The seat `user_id` fills, the administrator's first when the person holds both roles.

    `other_holders`: per seat, the active members holding its role. `409` once executed,
    `WITHDRAWAL_APPROVAL_INVALID` (DOM-14) when cancelled, already approved by this person, or
    no open seat matches a role of theirs (for the requester: no seat that nobody else
    could fill, decision B).
    """
    state = status.state
    if state is WithdrawalState.EXECUTED:
        raise KimokoError(ErrorCode.WITHDRAWAL_ALREADY_EXECUTED)
    if state is not WithdrawalState.AWAITING_APPROVALS:
        raise _invalid()  # cancelled, or both seats already filled
    if user_id in {status.approver(seat) for seat in Seat}:
        raise _invalid()  # one person, one approval
    for seat in Seat:
        if status.approvals.get(seat) is not None or seat.value not in roles:
            continue
        if user_id != status.requested_by:
            return SeatChoice(seat, requester_approved=False)
        other_seat = next(s for s in Seat if s is not seat)
        others = set(other_holders.get(seat, frozenset())) - {
            user_id,
            status.approver(other_seat),
        }
        if not others:  # decision B: nobody else could fill this seat
            return SeatChoice(seat, requester_approved=True)
    raise _invalid()


def require_cancellable(status: WithdrawalStatus) -> bool:
    """False when already cancelled (a replay changes nothing); `409` once executed."""
    if status.state is WithdrawalState.EXECUTED:
        raise KimokoError(ErrorCode.WITHDRAWAL_ALREADY_EXECUTED)
    return status.state is not WithdrawalState.CANCELLED
