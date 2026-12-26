"""Human lifting of an `uncertain` result (E10.4a; INV-11, DOM-07)."""

from __future__ import annotations

import itertools

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.publication.domain.checks import CheckOutcome, Severity
from kimoko.modules.publication.domain.override import (
    OverrideRefusal,
    OverrideTarget,
    decide_override,
    decide_page_override,
    require_reason,
)
from kimoko.modules.publication.domain.request_state import RequestState

OUT = CheckOutcome
OK = OverrideTarget(OUT.UNCERTAIN, Severity.BLOCKING, lifted=False, in_latest_finished_run=True)


def _refused(target: OverrideTarget, state: RequestState = RequestState.NEEDS_CORRECTION):
    with pytest.raises(KimokoError) as caught:
        decide_override(target, state)
    return caught.value


def test_a_blocking_uncertain_result_of_the_latest_campaign_can_be_lifted():
    decide_override(OK, RequestState.NEEDS_CORRECTION)  # no exception


@pytest.mark.parametrize("outcome", [o for o in OUT if o is not OUT.UNCERTAIN])
def test_only_an_uncertain_result_is_lifted_never_failed_error_skipped_or_passed(outcome):
    refused = _refused(OverrideTarget(outcome, Severity.BLOCKING, False, True))
    assert refused.code is ErrorCode.CHECK_NOT_OVERRIDABLE
    assert refused.extensions["reason"] == OverrideRefusal.NOT_UNCERTAIN.value


@pytest.mark.parametrize("severity", [Severity.WARNING, Severity.INFO])
def test_a_warning_is_not_lifted(severity):
    refused = _refused(OverrideTarget(OUT.UNCERTAIN, severity, False, True))
    assert refused.extensions["reason"] == OverrideRefusal.NOT_BLOCKING.value


def test_a_result_is_lifted_once():
    refused = _refused(OverrideTarget(OUT.UNCERTAIN, Severity.BLOCKING, True, True))
    assert refused.extensions["reason"] == OverrideRefusal.ALREADY_LIFTED.value


def test_a_result_of_an_earlier_campaign_is_not_lifted():
    refused = _refused(OverrideTarget(OUT.UNCERTAIN, Severity.BLOCKING, False, False))
    assert refused.extensions["reason"] == OverrideRefusal.NOT_LATEST_RUN.value


@pytest.mark.parametrize(
    "state", [s for s in RequestState if s is not RequestState.NEEDS_CORRECTION]
)
def test_the_request_must_be_in_needs_correction(state):
    assert _refused(OK, state).code is ErrorCode.PUBLICATION_INVALID_TRANSITION


@pytest.mark.parametrize(
    ("outcome", "severity", "lifted", "latest", "state"),
    list(
        itertools.product(
            OUT, Severity, (False, True), (False, True), (RequestState.NEEDS_CORRECTION,)
        )
    ),
)
def test_the_decision_allows_exactly_one_case(outcome, severity, lifted, latest, state):
    target = OverrideTarget(outcome, severity, lifted, latest)
    allowed = outcome is OUT.UNCERTAIN and severity is Severity.BLOCKING and not lifted and latest
    if allowed:
        decide_override(target, state)
    else:
        assert _refused(target, state).code is ErrorCode.CHECK_NOT_OVERRIDABLE


def test_the_reason_is_trimmed_and_between_10_and_1000_characters():
    assert require_reason("  Vérifié avec l'auteur.  ") == "Vérifié avec l'auteur."
    assert len(require_reason("x" * 1000)) == 1000
    for bad in ("", "court", " " * 20, "x" * 1001, "123456789 "):
        with pytest.raises(KimokoError) as caught:
            require_reason(bad)
        assert caught.value.field_errors[0].field == "reason"


# --- The campaign of a future page (E11.7c, ADR 0081) ---------------------------------------


def test_a_doubt_of_a_future_page_is_lifted_while_the_request_stays_published():
    decide_page_override(OK, RequestState.PUBLISHED, publication_online=True)


@pytest.mark.parametrize(
    ("state", "online"),
    [
        (RequestState.PUBLISHED, False),  # suspended, withdrawn, expired
        (RequestState.NEEDS_CORRECTION, True),
        (RequestState.READY, True),
    ],
)
def test_a_future_page_is_decided_only_on_a_publication_online(state: RequestState, online: bool):
    with pytest.raises(KimokoError) as caught:
        decide_page_override(OK, state, publication_online=online)
    assert caught.value.code is ErrorCode.PUBLICATION_INVALID_TRANSITION


@pytest.mark.parametrize(
    ("target", "reason"),
    [
        (OverrideTarget(OUT.FAILED, Severity.BLOCKING, False, True), OverrideRefusal.NOT_UNCERTAIN),
        (
            OverrideTarget(OUT.SKIPPED, Severity.BLOCKING, False, True),
            OverrideRefusal.NOT_UNCERTAIN,
        ),
        (
            OverrideTarget(OUT.UNCERTAIN, Severity.WARNING, False, True),
            OverrideRefusal.NOT_BLOCKING,
        ),
        (
            OverrideTarget(OUT.UNCERTAIN, Severity.BLOCKING, True, True),
            OverrideRefusal.ALREADY_LIFTED,
        ),
        (
            OverrideTarget(OUT.UNCERTAIN, Severity.BLOCKING, False, False),
            OverrideRefusal.NOT_LATEST_RUN,
        ),
    ],
)
def test_a_future_page_follows_the_same_rules_on_results(
    target: OverrideTarget, reason: OverrideRefusal
):
    with pytest.raises(KimokoError) as caught:
        decide_page_override(target, RequestState.PUBLISHED, publication_online=True)
    assert caught.value.code is ErrorCode.CHECK_NOT_OVERRIDABLE
    assert caught.value.extensions["reason"] == reason.value
