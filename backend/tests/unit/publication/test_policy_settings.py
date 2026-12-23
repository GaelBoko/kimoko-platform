"""What an organisation may set on a global rule (E10.4b; API-12, INV-11)."""

from __future__ import annotations

import itertools

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.publication.domain.checks import Severity
from kimoko.modules.publication.domain.policy_settings import (
    ALLOWED_PARAMETERS,
    RuleRow,
    effective,
    require_may_set,
    validate_parameters,
)

B, W, INF = Severity.BLOCKING, Severity.WARNING, Severity.INFO
RANK = {INF: 1, W: 2, B: 3}


def _rule(severity: Severity, rejects: bool = False, active: bool = True, **parameters: object):
    return RuleRow(severity, rejects, active, parameters)


def test_only_the_parameters_a_rule_reads_are_accepted():
    assert validate_parameters("privacy.pii", {"high_confidence": 0.9}) == {"high_confidence": 0.9}
    assert validate_parameters("quality.legibility", {"min_quality_score": 1}) == {
        "min_quality_score": 1.0
    }
    assert validate_parameters("privacy.pii", {}) == {}
    assert set(ALLOWED_PARAMETERS) == {"privacy.pii", "quality.legibility"}


@pytest.mark.parametrize(
    ("code", "parameters"),
    [
        ("privacy.pii", {"min_quality_score": 0.5}),  # the other rule's parameter
        ("privacy.pii", {"unknown": 1}),
        ("integrity.hash", {"high_confidence": 0.5}),  # a rule that reads none
        ("no.such_rule", {"x": 1}),
    ],
)
def test_an_unknown_parameter_is_refused(code, parameters):
    with pytest.raises(KimokoError) as caught:
        validate_parameters(code, parameters)
    assert caught.value.code is ErrorCode.VALIDATION_ERROR
    assert caught.value.field_errors[0].code == "UNKNOWN_PARAMETER"
    assert caught.value.field_errors[0].field.startswith("parameters.")


@pytest.mark.parametrize("value", [-0.01, 1.01, 2, -1, True, False, "0.5", None, [0.5]])
def test_a_parameter_is_a_number_from_0_to_1(value):
    with pytest.raises(KimokoError) as caught:
        validate_parameters("privacy.pii", {"high_confidence": value})
    assert caught.value.field_errors[0].code == "OUT_OF_RANGE"


@pytest.mark.parametrize("value", [0, 1, 0.0, 1.0, 0.5])
def test_the_bounds_are_included(value):
    assert validate_parameters("privacy.pii", {"high_confidence": value}) == {
        "high_confidence": float(value)
    }


@pytest.mark.parametrize(
    ("severity", "active", "wanted", "refused"),
    [
        (B, True, False, True),  # a blocking rule is not switched off
        (B, True, True, False),
        (W, True, False, False),  # a warning may be
        (INF, True, False, False),
        (W, True, True, False),
        (B, False, True, True),  # a rule that is off is not switched on (phase 2)
        (W, False, True, True),
        (B, False, False, False),  # staying off is fine
        (W, False, False, False),
    ],
)
def test_the_organisation_cannot_switch_off_a_blocking_rule_nor_on_an_inactive_one(
    severity, active, wanted, refused
):
    glob = _rule(severity, active=active)
    if refused:
        with pytest.raises(KimokoError) as caught:
            require_may_set(glob, is_active=wanted)
        assert caught.value.code is ErrorCode.POLICY_NOT_WEAKENABLE
    else:
        require_may_set(glob, is_active=wanted)


def test_without_a_version_of_the_organisation_the_global_rule_runs():
    glob = _rule(B, True, True, high_confidence=0.8)
    assert effective(glob, None) is glob


def test_the_organisation_parameters_replace_the_global_ones():
    merged = effective(_rule(B, high_confidence=0.8), _rule(B, high_confidence=0.95))
    assert dict(merged.parameters) == {"high_confidence": 0.95}


@pytest.mark.parametrize(
    ("g_sev", "o_sev", "g_rej", "o_rej", "g_act", "o_act"),
    list(
        itertools.product(
            Severity, Severity, (False, True), (False, True), (False, True), (False, True)
        )
    ),
)
def test_the_merged_rule_is_never_weaker_than_the_global_one(
    g_sev, o_sev, g_rej, o_rej, g_act, o_act
):
    glob, mine = _rule(g_sev, g_rej, g_act), _rule(o_sev, o_rej, o_act)

    merged = effective(glob, mine)

    assert RANK[merged.severity] == max(RANK[g_sev], RANK[o_sev])
    assert RANK[merged.severity] >= RANK[g_sev]
    assert merged.rejects_definitively == (g_rej or o_rej)
    assert merged.rejects_definitively >= g_rej
    if not g_act:
        assert merged.is_active is False  # the organisation cannot switch a rule on
    elif g_sev is B:
        assert merged.is_active is True  # nor a blocking one off, whatever its row says
    else:
        assert merged.is_active == o_act


def test_a_global_rule_hardened_after_the_organisation_version_wins():
    # The organisation set a warning off while the global rule was a warning; the global rule
    # then became blocking and a definitive rejection: the old row does not weaken it.
    old_row = _rule(W, False, False)
    hardened = _rule(B, True, True)

    merged = effective(hardened, old_row)

    assert (merged.severity, merged.rejects_definitively, merged.is_active) == (B, True, True)
