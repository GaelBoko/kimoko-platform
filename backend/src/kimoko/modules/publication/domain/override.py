"""Human lifting of an `uncertain` check result (E10.4a; INV-11, DB-17, DOM-07). Pure.

Only a blocking `uncertain` result of the latest finished campaign of a request in
`needs_correction` can be lifted, once. `failed`, `error` and `skipped` never are: a person cannot
turn them into a success (INV-11); the database refuses a lifted `failed` too
(`ck_check_override_only_uncertain`). A recheck opens a new campaign whose results start unlifted:
a lifting is not carried over (ADR 0064).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.modules.publication.domain.checks import CheckOutcome, Severity
from kimoko.modules.publication.domain.request_state import RequestState

__all__ = [
    "REASON_MAX_LENGTH",
    "REASON_MIN_LENGTH",
    "OverrideRefusal",
    "OverrideTarget",
    "decide_override",
    "decide_page_override",
    "require_reason",
]

REASON_MIN_LENGTH = 10
REASON_MAX_LENGTH = 1000


class OverrideRefusal(StrEnum):
    NOT_UNCERTAIN = "not_uncertain"
    NOT_BLOCKING = "not_blocking"
    ALREADY_LIFTED = "already_lifted"
    NOT_LATEST_RUN = "not_latest_run"


@dataclass(frozen=True, slots=True)
class OverrideTarget:
    outcome: CheckOutcome
    severity: Severity
    lifted: bool
    in_latest_finished_run: bool


def decide_override(target: OverrideTarget, request_state: RequestState) -> None:
    """Raise unless the result may be lifted. The state of the request is checked first: a
    request that is not in `needs_correction` is `PUBLICATION_INVALID_TRANSITION`."""
    if request_state is not RequestState.NEEDS_CORRECTION:
        raise KimokoError(
            ErrorCode.PUBLICATION_INVALID_TRANSITION,
            extensions={"from": request_state.value, "to": "override"},
        )
    refusal = _refusal(target)
    if refusal is not None:
        raise KimokoError(ErrorCode.CHECK_NOT_OVERRIDABLE, extensions={"reason": refusal.value})


def decide_page_override(
    target: OverrideTarget, request_state: RequestState, *, publication_online: bool
) -> None:
    """The same rules for a result of the campaign of a future page (E11.7c, ADR 0081): the
    request stays `published` (ADR 0079) and its publication must be online; the campaign must be
    the latest finished one of that page."""
    if request_state is not RequestState.PUBLISHED or not publication_online:
        raise KimokoError(
            ErrorCode.PUBLICATION_INVALID_TRANSITION,
            extensions={"from": request_state.value, "to": "override"},
        )
    refusal = _refusal(target)
    if refusal is not None:
        raise KimokoError(ErrorCode.CHECK_NOT_OVERRIDABLE, extensions={"reason": refusal.value})


def _refusal(target: OverrideTarget) -> OverrideRefusal | None:
    if target.outcome is not CheckOutcome.UNCERTAIN:  # INV-11: failed, error, skipped, passed
        return OverrideRefusal.NOT_UNCERTAIN
    if target.severity is not Severity.BLOCKING:
        return OverrideRefusal.NOT_BLOCKING
    if target.lifted:
        return OverrideRefusal.ALREADY_LIFTED
    if not target.in_latest_finished_run:
        return OverrideRefusal.NOT_LATEST_RUN
    return None


def require_reason(reason: str) -> str:
    """The reason a person gives, trimmed: 10 to 1000 characters (`422 VALIDATION_ERROR`)."""
    trimmed = reason.strip()
    if not REASON_MIN_LENGTH <= len(trimmed) <= REASON_MAX_LENGTH:
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR,
            field_errors=[FieldError("reason", "LENGTH", "length")],
        )
    return trimmed
