"""When a campaign of checks lets a publication through (E10.1; INV-11, R14)."""

from __future__ import annotations

import itertools

from kimoko.modules.publication.domain.checks import (
    CheckOutcome,
    CheckResult,
    Severity,
    counts_as_success,
    is_ready,
    is_rejected,
)

OUT = CheckOutcome
B, W = Severity.BLOCKING, Severity.WARNING


def _r(code: str, outcome: CheckOutcome, severity: Severity = B, **more: bool) -> CheckResult:
    return CheckResult(code, outcome, severity, **more)


def test_only_passed_is_a_success():
    assert counts_as_success(_r("a", OUT.PASSED))
    for outcome in (OUT.FAILED, OUT.UNCERTAIN, OUT.ERROR, OUT.SKIPPED):
        assert not counts_as_success(_r("a", outcome))


def test_an_uncertain_result_counts_once_a_person_has_lifted_it_and_nothing_else_does():
    assert counts_as_success(_r("a", OUT.UNCERTAIN, lifted=True))
    for outcome in (OUT.FAILED, OUT.ERROR, OUT.SKIPPED):
        assert not counts_as_success(_r("a", outcome, lifted=True))


def test_every_non_passed_blocking_outcome_stops_the_campaign():
    for outcome in (OUT.FAILED, OUT.UNCERTAIN, OUT.ERROR, OUT.SKIPPED):
        results = [_r("a", OUT.PASSED), _r("b", outcome)]
        assert not is_ready(results, {"a", "b"}), outcome
    assert is_ready([_r("a", OUT.PASSED), _r("b", OUT.PASSED)], {"a", "b"})


def test_a_warning_never_blocks_whatever_its_outcome():
    for outcome in CheckOutcome:
        assert is_ready([_r("a", OUT.PASSED), _r("w", outcome, W)], {"a"}), outcome


def test_a_campaign_missing_a_result_for_an_active_blocking_rule_is_not_ready():
    assert not is_ready([_r("a", OUT.PASSED)], {"a", "b"})
    assert not is_ready([], {"a"})
    assert not is_ready([_r("w", OUT.PASSED, W)], set())  # no blocking result at all


def test_a_definitive_rejection_is_any_non_passed_result_of_such_a_rule():
    for outcome in CheckOutcome:
        rejected = is_rejected([_r("v", outcome, rejects_definitively=True)])
        assert rejected == (outcome is not OUT.PASSED), outcome
    assert not is_rejected([_r("a", OUT.FAILED)])  # an ordinary rule does not reject


def test_exhaustive_pairs_of_blocking_results():
    """A campaign is ready exactly when each result counts as a success."""
    for first, second in itertools.product(CheckOutcome, repeat=2):
        for lifted in (False, True):
            results = [_r("a", first, lifted=lifted), _r("b", second, lifted=lifted)]
            expected = all(counts_as_success(r) for r in results)
            assert is_ready(results, {"a", "b"}) == expected
