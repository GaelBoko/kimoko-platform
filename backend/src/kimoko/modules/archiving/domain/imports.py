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

import hashlib
from collections.abc import Iterable, Mapping
from datetime import date
from enum import StrEnum
from types import MappingProxyType
from typing import Final
from uuid import UUID

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

__all__ = [
    "ACTIVE_STATES",
    "TERMINAL_STATES",
    "TRANSITIONS",
    "ImportState",
    "InvalidImportTransitionError",
    "can_transition",
    "consent_blocked",
    "is_reviewable",
    "is_terminal",
    "page_etag",
    "refuse_sacred",
    "require_transition",
    "unreviewed",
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


def page_etag(
    import_id: UUID,
    index: int,
    *,
    title: str | None,
    date_start: date | None,
    date_end: date | None,
    date_precision: str,
    sensitivity: str,
    reviewed: bool,
) -> str:
    """Strong ETag of a page of the review (API-03, ADR 0050): a digest of what the author may
    change, `reviewed` included, so an edit and a review that cross are noticed. The preview has
    no `updated_at`; the digest keeps this task free of a migration."""
    parts = (import_id, index, title, date_start, date_end, date_precision, sensitivity, reviewed)
    return f'"{hashlib.sha256(repr(parts).encode()).hexdigest()[:32]}"'


def refuse_sacred(sensitivity: str) -> None:
    """INV-12: a sacred knowledge is never published, so no page of an import is declared such
    during the review; the author keeps it out of the import and archives it by hand."""
    if sensitivity == "sacred":
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR,
            field_errors=[FieldError("sensitivity", "SACRED_NOT_ALLOWED", "invalid")],
        )


# The sensitivities whose archiving needs a consent recorded on the page (rights_and_consents,
# R5). A page of an import does not exist before the acceptance, so no consent can be given to it:
# such a page is kept out of the import and written by hand (ADR 0051).
CONSENT_SENSITIVITIES: Final = frozenset({"identifiable_person", "community_knowledge"})


def unreviewed(reviewed: Iterable[tuple[int, bool]]) -> list[int]:
    """Indices of the pages the author has not marked reviewed (R11, API-15)."""
    return [index for index, done in reviewed if not done]


def consent_blocked(sensitivities: Iterable[tuple[int, str]]) -> list[int]:
    """Indices of the pages declared with a sensitivity that needs a consent (DOM-10)."""
    return [index for index, level in sensitivities if level in CONSENT_SENSITIVITIES]
