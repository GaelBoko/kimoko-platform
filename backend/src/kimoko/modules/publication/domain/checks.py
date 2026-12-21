"""When a campaign of checks lets a publication through (E10.1; INV-11, R14, DB-17). Pure.

Only `passed` is a success. `uncertain`, `error` and `skipped` are never one, and `failed` is not
either. The single exception is an `uncertain` result that a person with the right has lifted
(E10.4): a lifted `failed` does not exist, the database refuses it
(`ck_check_override_only_uncertain`). The same rule is written in the view
`v_publication_run_ready`; `tests/invariants/test_inv_11_check_outcome.py` runs both on the same
cases.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from enum import StrEnum

__all__ = [
    "CheckOutcome",
    "CheckResult",
    "Severity",
    "counts_as_success",
    "is_ready",
    "is_rejected",
]


class CheckOutcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    UNCERTAIN = "uncertain"
    ERROR = "error"
    SKIPPED = "skipped"


class Severity(StrEnum):
    BLOCKING = "blocking"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True, slots=True)
class CheckResult:
    """What the rules need from a result; never any content (DB-17)."""

    policy_code: str
    outcome: CheckOutcome
    severity: Severity
    rejects_definitively: bool = False
    lifted: bool = False  # an `uncertain` result a person has lifted (E10.4)


def counts_as_success(result: CheckResult) -> bool:
    return result.outcome is CheckOutcome.PASSED or (
        result.outcome is CheckOutcome.UNCERTAIN and result.lifted
    )


def is_ready(results: Iterable[CheckResult], active_blocking_codes: Collection[str]) -> bool:
    """Every active blocking rule has a result, and every blocking result is a success.

    A campaign without a result for an active blocking rule is incomplete, so not ready
    (DATABASE_DESIGN.md §15.1); one without any blocking result is not ready either.
    """
    blocking = [r for r in results if r.severity is Severity.BLOCKING]
    if not blocking or not set(active_blocking_codes) <= {r.policy_code for r in blocking}:
        return False
    return all(counts_as_success(r) for r in blocking)


def is_rejected(results: Iterable[CheckResult]) -> bool:
    """A rule that rejects definitively (a virus, a sacred knowledge) was not `passed`."""
    return any(r.rejects_definitively and r.outcome is not CheckOutcome.PASSED for r in results)
