"""The trust triple: status, origin, validation (DOMAIN_MODEL.md §6.6, §7). Pure: no I/O.

The allowed transitions of validation are data (`validation_transition_rule`, H-01, DOM-08); this
module only says who may use a rule, and when a status needs an examiner (H-35, ADR 0025). The
origin is never changed through the API.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

STATUSES = (
    "documented_fact",
    "interpretation",
    "hypothesis",
    "emerging_idea",
    "experimental_result",
)
LEVELS = ("proposed", "under_review", "validated", "contested", "rejected")
INITIAL_LEVEL = "proposed"
# Levels that record who decided (`validated_by`, DB-12).
DECIDED_LEVELS = frozenset({"validated", "rejected"})
# H-35: once examined, the status of a content is changed by an examiner only.
EXAMINER_ROLES = frozenset({"archivist"})
MIN_REASON = 3
MAX_REASON = 2000


@dataclass(frozen=True, slots=True)
class TransitionRule:
    required_role: str
    requires_source: bool


def roles_allowed(
    rules: Sequence[TransitionRule], *, is_author: bool, sourced: bool
) -> frozenset[str]:
    """The roles that may take the transition on this content. `author` counts on the author's
    own documents only (DOM-08)."""
    return frozenset(
        rule.required_role
        for rule in rules
        if (sourced or not rule.requires_source) and (rule.required_role != "author" or is_author)
    )
