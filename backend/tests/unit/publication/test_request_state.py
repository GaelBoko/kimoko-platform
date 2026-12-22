"""State machine of a publication request (E10.1; DOMAIN_MODEL.md §6, DOM-07)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.publication.domain.request_state import (
    TERMINAL_STATES,
    TRANSITIONS,
    RequestState,
    can_transition,
    is_terminal,
    require_transition,
)

S = RequestState

ALLOWED = {
    (S.DRAFT, S.AWAITING_AUTHORIZATION),
    (S.DRAFT, S.CANCELLED),
    (S.AWAITING_AUTHORIZATION, S.AUTHORIZED),
    (S.AWAITING_AUTHORIZATION, S.CANCELLED),
    (S.AUTHORIZED, S.CHECKING),
    (S.CHECKING, S.NEEDS_CORRECTION),
    (S.CHECKING, S.REJECTED),
    (S.CHECKING, S.READY),
    (S.NEEDS_CORRECTION, S.CHECKING),
    (S.NEEDS_CORRECTION, S.CANCELLED),  # DOM-07
    (S.READY, S.PUBLISHED),
    (S.PUBLISHED, S.SUSPENDED),
    (S.PUBLISHED, S.WITHDRAWN),
    (S.PUBLISHED, S.EXPIRED),
    (S.SUSPENDED, S.PUBLISHED),
    (S.SUSPENDED, S.WITHDRAWN),
}


def test_the_transitions_are_exactly_the_documented_ones():
    found = {(source, target) for source, to in TRANSITIONS.items() for target in to}
    assert found == ALLOWED
    assert set(TRANSITIONS) == set(RequestState)


def test_a_request_can_only_be_published_once_ready():
    for source in RequestState:
        assert can_transition(source, S.PUBLISHED) == (source in {S.READY, S.SUSPENDED})
    assert not can_transition(S.NEEDS_CORRECTION, S.READY)  # a new campaign comes first
    assert not can_transition(S.CHECKING, S.PUBLISHED)


def test_the_terminal_states_lead_nowhere():
    assert {S.REJECTED, S.WITHDRAWN, S.EXPIRED, S.CANCELLED} == TERMINAL_STATES
    for state in TERMINAL_STATES:
        assert is_terminal(state)
        assert not any(can_transition(state, target) for target in RequestState)
    assert not is_terminal(S.NEEDS_CORRECTION)


def test_a_refused_transition_is_a_409_with_its_code():
    require_transition(S.DRAFT, S.AWAITING_AUTHORIZATION)
    with pytest.raises(KimokoError) as raised:
        require_transition(S.DRAFT, S.PUBLISHED)
    assert raised.value.code is ErrorCode.PUBLICATION_INVALID_TRANSITION
    assert raised.value.status == 409


@given(st.lists(st.sampled_from(list(RequestState)), max_size=30))
def test_no_path_publishes_without_checks_or_leaves_a_terminal_state(path: list[RequestState]):
    """Follow any sequence of wished states, keeping those the machine accepts."""
    state = S.DRAFT
    checked = False
    for wished in path:
        if not can_transition(state, wished):
            continue
        assert state not in TERMINAL_STATES
        state = wished
        checked = checked or state is S.READY
        if state is S.PUBLISHED:
            assert checked  # `published` is only reached through `ready`
