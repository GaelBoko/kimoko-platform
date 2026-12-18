"""State machine of an import (E7.1; DOMAIN_MODEL.md §6.3; ADR 0047)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kimoko.modules.archiving.domain.imports import (
    ACTIVE_STATES,
    TERMINAL_STATES,
    TRANSITIONS,
    ImportState,
    InvalidImportTransitionError,
    can_transition,
    is_reviewable,
    is_terminal,
    require_transition,
)

S = ImportState

# The diagram of §6.3, with `accepting` between the review and the acceptance (ADR 0047).
EXPECTED = {
    (S.UPLOADED, S.SCANNING),
    (S.SCANNING, S.CONVERTING),
    (S.SCANNING, S.FAILED),
    (S.CONVERTING, S.AWAITING_REVIEW),
    (S.CONVERTING, S.FAILED),
    (S.AWAITING_REVIEW, S.ACCEPTING),
    (S.AWAITING_REVIEW, S.REJECTED),
    (S.ACCEPTING, S.ACCEPTED),
    (S.ACCEPTING, S.FAILED),
}


def test_the_allowed_transitions_are_exactly_those_of_the_diagram():
    found = {(source, target) for source, to in TRANSITIONS.items() for target in to}
    assert found == EXPECTED


def test_every_state_has_a_row():
    assert set(TRANSITIONS) == set(ImportState)


def test_failed_accepted_and_rejected_are_terminal():
    assert {S.FAILED, S.ACCEPTED, S.REJECTED} == TERMINAL_STATES
    assert set(ImportState) - TERMINAL_STATES == ACTIVE_STATES
    assert all(is_terminal(state) for state in TERMINAL_STATES)
    assert not any(is_terminal(state) for state in ACTIVE_STATES)


def test_an_acceptance_cannot_skip_the_review_or_the_archiving():
    for target in (S.ACCEPTED, S.ACCEPTING):
        for source in (S.UPLOADED, S.SCANNING, S.CONVERTING):
            assert not can_transition(source, target)
    assert not can_transition(S.AWAITING_REVIEW, S.ACCEPTED)


def test_only_the_review_state_is_reviewable():
    assert [state for state in ImportState if is_reviewable(state)] == [S.AWAITING_REVIEW]


def test_a_refused_transition_names_both_states():
    with pytest.raises(InvalidImportTransitionError) as raised:
        require_transition(S.ACCEPTED, S.FAILED)
    assert (raised.value.source, raised.value.target) == (S.ACCEPTED, S.FAILED)
    require_transition(S.ACCEPTING, S.FAILED)  # allowed: no error


@given(st.lists(st.sampled_from(list(ImportState)), max_size=40))
def test_no_sequence_of_events_leaves_a_terminal_state(targets):
    state = S.UPLOADED
    left_terminal = False
    for target in targets:
        if can_transition(state, target):
            left_terminal = left_terminal or is_terminal(state)
            state = target
    assert not left_terminal


@given(st.lists(st.sampled_from(list(ImportState)), max_size=40))
def test_an_accepted_import_went_through_the_review(targets):
    state, seen = S.UPLOADED, [S.UPLOADED]
    for target in targets:
        if can_transition(state, target):
            state = target
            seen.append(state)
    if S.ACCEPTED in seen:
        assert seen.index(S.AWAITING_REVIEW) < seen.index(S.ACCEPTING) < seen.index(S.ACCEPTED)


# --- Review of a page (E7.3b; ADR 0050) ------------------------------------------------------

from datetime import date  # noqa: E402
from uuid import UUID  # noqa: E402

from kimoko.core.errors import ErrorCode, KimokoError  # noqa: E402
from kimoko.modules.archiving.domain.imports import (  # noqa: E402
    consent_blocked,
    page_etag,
    refuse_sacred,
    unreviewed,
)

_IMPORT = UUID("0193a1b2-0000-7000-8000-000000000001")
_PAGE = {
    "title": None,
    "date_start": None,
    "date_end": None,
    "date_precision": "undated",
    "sensitivity": "none",
    "reviewed": False,
}


def test_the_etag_follows_every_editable_field_and_the_page():
    base = page_etag(_IMPORT, 1, **_PAGE)
    assert page_etag(_IMPORT, 1, **_PAGE) == base  # stable
    assert (base[0], base[-1]) == ('"', '"')
    changed = [
        page_etag(_IMPORT, 2, **_PAGE),
        page_etag(UUID(int=_IMPORT.int + 1), 1, **_PAGE),
        page_etag(_IMPORT, 1, **(_PAGE | {"title": "t"})),
        page_etag(
            _IMPORT, 1, **(_PAGE | {"date_start": date(1958, 1, 1), "date_precision": "year"})
        ),
        page_etag(_IMPORT, 1, **(_PAGE | {"date_end": date(1958, 1, 1)})),
        page_etag(_IMPORT, 1, **(_PAGE | {"sensitivity": "personal_data"})),
        page_etag(_IMPORT, 1, **(_PAGE | {"reviewed": True})),
    ]
    assert len({base, *changed}) == len(changed) + 1  # all different


def test_sacred_is_refused_and_the_other_levels_are_not():
    with pytest.raises(KimokoError) as refused:
        refuse_sacred("sacred")  # INV-12
    assert refused.value.code is ErrorCode.VALIDATION_ERROR
    assert refused.value.field_errors[0].code == "SACRED_NOT_ALLOWED"
    for level in (
        "none",
        "personal_data",
        "identifiable_person",
        "community_knowledge",
        "restricted",
    ):
        refuse_sacred(level)


def test_the_pages_not_reviewed_are_listed_in_order():
    assert unreviewed([(1, True), (2, False), (3, True), (4, False)]) == [2, 4]
    assert unreviewed([(1, True)]) == []


def test_only_the_sensitivities_that_need_a_consent_block_the_acceptance():
    levels = [
        (1, "none"),
        (2, "identifiable_person"),
        (3, "personal_data"),
        (4, "community_knowledge"),
        (5, "restricted"),
    ]
    assert consent_blocked(levels) == [2, 4]
