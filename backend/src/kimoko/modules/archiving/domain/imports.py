"""State machine of an import (E7.1; DOMAIN_MODEL.md §6.3, §9.10; ADR 0047). Pure.

```
uploaded -> scanning -> converting -> awaiting_review -> accepting -> accepted
               |             |              |                |
               +-> failed <--+              +-> rejected     +-> failed
```

`accepting` is the state of the asynchronous acceptance (API-15): the pages are archived one by one,
each in its own transaction, and a failure turns the import into `failed` while the pages already
archived stay archived (INV-1). It is not in the diagram of §6.3, which went straight from
`awaiting_review` to `accepted`: see ADR 0047.

`failed`, `accepted` and `rejected` are terminal; an import that failed is retried by creating a new
import. The transitions are data, and the trigger `trg_a_imported_file_transition` of the database
carries the same table (a test compares them).
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Final

__all__ = [
    "ACTIVE_STATES",
    "TERMINAL_STATES",
    "TRANSITIONS",
    "ImportState",
    "InvalidImportTransitionError",
    "can_transition",
    "is_reviewable",
    "is_terminal",
    "require_transition",
]


class ImportState(StrEnum):
    UPLOADED = "uploaded"
    SCANNING = "scanning"
    CONVERTING = "converting"
    AWAITING_REVIEW = "awaiting_review"
    ACCEPTING = "accepting"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    FAILED = "failed"


_S = ImportState

TRANSITIONS: Final[Mapping[ImportState, frozenset[ImportState]]] = MappingProxyType(
    {
        _S.UPLOADED: frozenset({_S.SCANNING}),
        # Infected, forbidden type or different hash: `failed` (§6.3).
        _S.SCANNING: frozenset({_S.CONVERTING, _S.FAILED}),
        _S.CONVERTING: frozenset({_S.AWAITING_REVIEW, _S.FAILED}),
        _S.AWAITING_REVIEW: frozenset({_S.ACCEPTING, _S.REJECTED}),
        _S.ACCEPTING: frozenset({_S.ACCEPTED, _S.FAILED}),
        _S.ACCEPTED: frozenset(),
        _S.REJECTED: frozenset(),
        _S.FAILED: frozenset(),
    }
)

TERMINAL_STATES: Final = frozenset(state for state, to in TRANSITIONS.items() if not to)
# R13: one import at a time per document, until it ends.
ACTIVE_STATES: Final = frozenset(ImportState) - TERMINAL_STATES


class InvalidImportTransitionError(ValueError):
    """The import cannot go from `source` to `target`."""

    def __init__(self, source: ImportState, target: ImportState) -> None:
        super().__init__(f"import cannot go from {source} to {target}")
        self.source = source
        self.target = target


def can_transition(source: ImportState, target: ImportState) -> bool:
    return target in TRANSITIONS[source]


def require_transition(source: ImportState, target: ImportState) -> None:
    if not can_transition(source, target):
        raise InvalidImportTransitionError(source, target)


def is_terminal(state: ImportState) -> bool:
    return state in TERMINAL_STATES


def is_reviewable(state: ImportState) -> bool:
    """Only here may the author edit the metadata of a page or mark it reviewed (API-10)."""
    return state is ImportState.AWAITING_REVIEW
