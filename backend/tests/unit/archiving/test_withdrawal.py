"""Withdrawal of an archived page: request, seats and decision B (E12.4a, H-02, ADR 0088)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.ids import new_id
from kimoko.modules.archiving.domain.withdrawal import (
    NOTICE_MAX,
    REASON_MAX,
    Approval,
    Seat,
    WithdrawalReason,
    WithdrawalState,
    WithdrawalStatus,
    choose_seat,
    require_cancellable,
    validate_request,
)

AT = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
REQUESTER, ADMIN, ARCHIVIST, OTHER_ADMIN, OTHER_ARCHIVIST = (new_id() for _ in range(5))
REASON = "Une obligation légale impose le retrait."
NOTICE = "Page retirée à la demande de l'autorité."


def _status(
    *,
    admin: UUID | None = None,
    archivist: UUID | None = None,
    executed: bool = False,
    cancelled: bool = False,
) -> WithdrawalStatus:
    return WithdrawalStatus(
        requested_by=REQUESTER,
        approvals={
            Seat.ORG_ADMIN: None if admin is None else Approval(admin, AT),
            Seat.ARCHIVIST: None if archivist is None else Approval(archivist, AT),
        },
        executed_at=AT if executed else None,
        cancelled_at=AT if cancelled else None,
    )


def _holders(
    admins: set[UUID] | None = None, archivists: set[UUID] | None = None
) -> dict[Seat, frozenset[UUID]]:
    return {
        Seat.ORG_ADMIN: frozenset(admins if admins is not None else {ADMIN}),
        Seat.ARCHIVIST: frozenset(archivists if archivists is not None else {ARCHIVIST}),
    }


def _code(error: pytest.ExceptionInfo[KimokoError]) -> ErrorCode:
    return error.value.code


# --- Request ------------------------------------------------------------------------------


def test_a_request_keeps_the_trimmed_texts():
    assert validate_request(
        WithdrawalReason.PERSONAL_DATA, f"  {REASON} ", f"\n{NOTICE}", crypto_shred=True
    ) == (REASON, NOTICE)


@pytest.mark.parametrize(
    ("reason", "notice", "fields"),
    [
        ("court", NOTICE, {"reason_text"}),
        ("          ", NOTICE, {"reason_text"}),  # spaces only
        ("x" * (REASON_MAX + 1), NOTICE, {"reason_text"}),
        (REASON, "brève", {"public_notice"}),
        (REASON, "x" * (NOTICE_MAX + 1), {"public_notice"}),
        ("court", "brève", {"reason_text", "public_notice"}),  # every faulty field at once
    ],
)
def test_texts_out_of_bounds_are_refused(reason: str, notice: str, fields: set[str]):
    with pytest.raises(KimokoError) as error:
        validate_request(WithdrawalReason.LEGAL_OBLIGATION, reason, notice, crypto_shred=False)
    assert _code(error) is ErrorCode.VALIDATION_ERROR
    assert {f.field for f in error.value.field_errors} == fields


def test_crypto_shredding_is_refused_for_sacred_knowledge():
    """DB-15: only a legal obligation or personal data may destroy the key of the page."""
    with pytest.raises(KimokoError) as error:
        validate_request(WithdrawalReason.SACRED_KNOWLEDGE, REASON, NOTICE, crypto_shred=True)
    assert [f.field for f in error.value.field_errors] == ["crypto_shred"]
    validate_request(WithdrawalReason.SACRED_KNOWLEDGE, REASON, NOTICE, crypto_shred=False)


# --- State ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "state"),
    [
        (_status(), WithdrawalState.AWAITING_APPROVALS),
        (_status(admin=ADMIN), WithdrawalState.AWAITING_APPROVALS),
        (_status(admin=ADMIN, archivist=ARCHIVIST), WithdrawalState.APPROVED),
        (_status(cancelled=True), WithdrawalState.CANCELLED),
        (_status(admin=ADMIN, archivist=ARCHIVIST, executed=True), WithdrawalState.EXECUTED),
    ],
)
def test_the_state_is_derived_from_the_dates(status: WithdrawalStatus, state: WithdrawalState):
    assert status.state is state


# --- Seats ------------------------------------------------------------------------------------


def test_each_role_fills_its_own_seat():
    assert choose_seat(_status(), ADMIN, {"org_admin"}, other_holders=_holders()).seat is (
        Seat.ORG_ADMIN
    )
    assert choose_seat(_status(), ARCHIVIST, {"archivist"}, other_holders=_holders()).seat is (
        Seat.ARCHIVIST
    )


def test_a_person_with_both_roles_fills_the_administrator_seat_first():
    choice = choose_seat(_status(), ADMIN, {"org_admin", "archivist"}, other_holders=_holders())
    assert choice.seat is Seat.ORG_ADMIN
    after = _status(admin=OTHER_ADMIN)
    assert (
        choose_seat(after, ADMIN, {"org_admin", "archivist"}, other_holders=_holders()).seat
        is Seat.ARCHIVIST
    )


def test_one_person_never_approves_twice():
    with pytest.raises(KimokoError) as error:
        choose_seat(
            _status(admin=ADMIN), ADMIN, {"org_admin", "archivist"}, other_holders=_holders()
        )
    assert _code(error) is ErrorCode.WITHDRAWAL_APPROVAL_INVALID


@pytest.mark.parametrize("roles", [set(), {"author"}, {"org_admin"}])
def test_an_approver_without_the_role_of_the_open_seat_is_refused(roles: set[str]):
    with pytest.raises(KimokoError) as error:
        choose_seat(_status(admin=ADMIN), OTHER_ADMIN, roles, other_holders=_holders())
    assert _code(error) is ErrorCode.WITHDRAWAL_APPROVAL_INVALID


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (_status(admin=ADMIN, archivist=ARCHIVIST), ErrorCode.WITHDRAWAL_APPROVAL_INVALID),
        (_status(cancelled=True), ErrorCode.WITHDRAWAL_APPROVAL_INVALID),
        (
            _status(admin=ADMIN, archivist=ARCHIVIST, executed=True),
            ErrorCode.WITHDRAWAL_ALREADY_EXECUTED,
        ),
    ],
)
def test_a_closed_request_takes_no_approval(status: WithdrawalStatus, code: ErrorCode):
    with pytest.raises(KimokoError) as error:
        choose_seat(status, OTHER_ARCHIVIST, {"archivist", "org_admin"}, other_holders=_holders())
    assert _code(error) is code


def test_decision_b_refuses_the_requester_when_someone_else_holds_the_role():
    holders = _holders(archivists={REQUESTER, ARCHIVIST})
    with pytest.raises(KimokoError) as error:
        choose_seat(_status(), REQUESTER, {"archivist"}, other_holders=holders)
    assert _code(error) is ErrorCode.WITHDRAWAL_APPROVAL_INVALID


def test_decision_b_lets_the_requester_approve_when_alone_in_the_role():
    holders = _holders(archivists={REQUESTER})
    choice = choose_seat(_status(), REQUESTER, {"archivist"}, other_holders=holders)
    assert choice.seat is Seat.ARCHIVIST
    assert choice.requester_approved is True


def test_decision_b_does_not_count_the_approver_of_the_other_seat():
    """The administrator, also archivist, filled the administrator seat: they cannot fill the
    archivist seat too, so the requester, the only other archivist, may."""
    holders = _holders(admins={ADMIN}, archivists={REQUESTER, ADMIN})
    choice = choose_seat(_status(admin=ADMIN), REQUESTER, {"archivist"}, other_holders=holders)
    assert choice == choice.__class__(Seat.ARCHIVIST, requester_approved=True)


def test_decision_b_tries_the_next_seat_of_the_requester():
    """Administrator and archivist, the requester gives way on the administrator seat (another
    administrator exists) and takes the archivist seat (nobody else holds it)."""
    holders = _holders(admins={REQUESTER, OTHER_ADMIN}, archivists={REQUESTER})
    choice = choose_seat(_status(), REQUESTER, {"org_admin", "archivist"}, other_holders=holders)
    assert choice.seat is Seat.ARCHIVIST
    assert choice.requester_approved is True


# --- Cancellation -----------------------------------------------------------------------------


def test_cancellation():
    assert require_cancellable(_status()) is True
    assert require_cancellable(_status(admin=ADMIN, archivist=ARCHIVIST)) is True
    assert require_cancellable(_status(cancelled=True)) is False  # a replay changes nothing
    with pytest.raises(KimokoError) as error:
        require_cancellable(_status(admin=ADMIN, archivist=ARCHIVIST, executed=True))
    assert _code(error) is ErrorCode.WITHDRAWAL_ALREADY_EXECUTED


# --- Property: two distinct people, one per seat ----------------------------------------------

PEOPLE = (REQUESTER, ADMIN, ARCHIVIST, OTHER_ADMIN, OTHER_ARCHIVIST)
ROLE_SETS = st.sampled_from(
    [
        frozenset(),
        frozenset({"org_admin"}),
        frozenset({"archivist"}),
        frozenset({"org_admin", "archivist"}),
    ]
)


@given(
    st.lists(st.tuples(st.sampled_from(PEOPLE), ROLE_SETS), min_size=1, max_size=8),
    st.frozensets(st.sampled_from(PEOPLE)),
    st.frozensets(st.sampled_from(PEOPLE)),
)
def test_any_sequence_of_approvals_fills_each_seat_with_a_distinct_holder(
    attempts: list[tuple[UUID, frozenset[str]]],
    admins: frozenset[UUID],
    archivists: frozenset[UUID],
):
    approvals: dict[Seat, Approval | None] = {Seat.ORG_ADMIN: None, Seat.ARCHIVIST: None}
    for user, roles in attempts:
        status = WithdrawalStatus(REQUESTER, dict(approvals), None, None)
        holders = {Seat.ORG_ADMIN: admins, Seat.ARCHIVIST: archivists}
        try:
            choice = choose_seat(status, user, roles, other_holders=holders)
        except KimokoError as error:
            refused = error.code
            assert refused is ErrorCode.WITHDRAWAL_APPROVAL_INVALID
            continue
        assert approvals[choice.seat] is None  # never a seat twice
        assert choice.seat.value in roles  # always through the role of the seat
        assert choice.requester_approved == (user == REQUESTER)
        approvals[choice.seat] = Approval(user, AT)
    filled = [a.user_id for a in approvals.values() if a is not None]
    assert len(filled) == len(set(filled))  # two distinct people
