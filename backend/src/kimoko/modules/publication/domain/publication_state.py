"""State machine of a publication (DOMAIN_MODEL.md §6.5, R17; E12.1).

    published <-> suspended        published -> withdrawn | expired        suspended -> withdrawn

`withdrawn` and `expired` are terminal: republishing is a new request. The request follows its
publication from `published` on (same values, `request_state`); the service moves both together.
Pure: no I/O.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

from kimoko.core.errors import ErrorCode, KimokoError

__all__ = [
    "ENDED_STATES",
    "LIVE_STATES",
    "PublicationState",
    "can_move",
    "is_public",
    "require_live",
    "require_move",
]


class PublicationState(StrEnum):
    PUBLISHED = "published"
    SUSPENDED = "suspended"
    WITHDRAWN = "withdrawn"
    EXPIRED = "expired"


_S = PublicationState
_MOVES: Final[dict[PublicationState, frozenset[PublicationState]]] = {
    _S.PUBLISHED: frozenset({_S.SUSPENDED, _S.WITHDRAWN, _S.EXPIRED}),
    _S.SUSPENDED: frozenset({_S.PUBLISHED, _S.WITHDRAWN}),
    _S.WITHDRAWN: frozenset(),
    _S.EXPIRED: frozenset(),
}
# `ck_publication_ended`: the states that carry `ended_at`; the public copy is deleted (H-23).
ENDED_STATES: Final = frozenset({_S.WITHDRAWN, _S.EXPIRED})


def can_move(source: PublicationState, target: PublicationState) -> bool:
    return target in _MOVES[source]


def require_move(source: PublicationState, target: PublicationState) -> None:
    """`PUBLICATION_INVALID_TRANSITION` (409) unless `source` may go to `target`."""
    if not can_move(source, target):
        raise KimokoError(
            ErrorCode.PUBLICATION_INVALID_TRANSITION,
            extensions={"from": source.value, "to": target.value},
        )


def is_public(state: PublicationState) -> bool:
    """Only a `published` publication has a public copy (API-17; ADR 0073, decision 2)."""
    return state is PublicationState.PUBLISHED


# Its options may change while it is in force, online or suspended (E12.1c2, ADR 0085).
LIVE_STATES: Final = frozenset({_S.PUBLISHED, _S.SUSPENDED})


def require_live(state: PublicationState) -> None:
    """`PUBLICATION_INVALID_TRANSITION` (409) once withdrawn or expired: an ended publication is
    never changed; publishing again is a new request."""
    if state not in LIVE_STATES:
        raise KimokoError(
            ErrorCode.PUBLICATION_INVALID_TRANSITION,
            extensions={"from": state.value, "to": state.value},
        )
