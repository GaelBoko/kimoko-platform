"""What an organisation may set on a global rule, and the rule that then applies (E10.4b; API-12,
INV-11). Pure.

An organisation sets *parameters*; it never weakens a rule. The merge below is the one the
database guard (`trg_publication_policy_guard`) enforces at write time, written again here so a
global rule hardened *after* an organisation's version still wins at read time.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.modules.publication.domain.checks import Severity

__all__ = [
    "ALLOWED_PARAMETERS",
    "RuleRow",
    "effective",
    "require_may_set",
    "validate_parameters",
]

# Parameters a rule reads (`domain/rules.py`), each a number in [0, 1].
ALLOWED_PARAMETERS: Final[Mapping[str, frozenset[str]]] = {
    "privacy.pii": frozenset({"high_confidence"}),
    "quality.legibility": frozenset({"min_quality_score"}),
}

_RANK: Final = {Severity.INFO: 1, Severity.WARNING: 2, Severity.BLOCKING: 3}


@dataclass(frozen=True, slots=True)
class RuleRow:
    severity: Severity
    rejects_definitively: bool
    is_active: bool
    parameters: Mapping[str, object]


def _error(field: str, code: str) -> KimokoError:
    return KimokoError(ErrorCode.VALIDATION_ERROR, field_errors=[FieldError(field, code, code)])


def validate_parameters(code: str, parameters: Mapping[str, object]) -> dict[str, float]:
    """Only the parameters the rule reads, each a number from 0 to 1 (`422` otherwise)."""
    allowed = ALLOWED_PARAMETERS.get(code, frozenset())
    checked: dict[str, float] = {}
    for key, value in parameters.items():
        if key not in allowed:
            raise _error(f"parameters.{key}", "UNKNOWN_PARAMETER")
        if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 1:
            raise _error(f"parameters.{key}", "OUT_OF_RANGE")
        checked[key] = float(value)
    return checked


def require_may_set(global_rule: RuleRow, *, is_active: bool) -> None:
    """The organisation may not switch off a blocking rule, nor switch on one that is off
    (`409 POLICY_NOT_WEAKENABLE`, API-12)."""
    if (global_rule.is_active and global_rule.severity is Severity.BLOCKING and not is_active) or (
        is_active and not global_rule.is_active
    ):
        raise KimokoError(ErrorCode.POLICY_NOT_WEAKENABLE)


def effective(global_rule: RuleRow, organization_rule: RuleRow | None) -> RuleRow:
    """The rule that runs: never weaker than the global one, whatever the organisation's row."""
    if organization_rule is None:
        return global_rule
    severity = max(global_rule.severity, organization_rule.severity, key=_RANK.__getitem__)
    blocking_on = global_rule.is_active and global_rule.severity is Severity.BLOCKING
    return RuleRow(
        severity=severity,
        rejects_definitively=global_rule.rejects_definitively
        or organization_rule.rejects_definitively,
        is_active=global_rule.is_active and (blocking_on or organization_rule.is_active),
        parameters=organization_rule.parameters,
    )
