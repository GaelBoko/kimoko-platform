"""State machine of a publication request (E10.1; DOMAIN_MODEL.md §6, DOM-07). Pure.

```
draft -> awaiting_authorization -> authorized -> checking -> ready -> published
  |             |                                  |  ^                 |  ^
  |             |                                  v  |                 v  |
  +-> cancelled <-+--- needs_correction <----------+--+              suspended
                         checking -> rejected                  published -> withdrawn | expired
                                                               suspended -> withdrawn
```

`cancelled`, `rejected`, `withdrawn` and `expired` are terminal. A request in `needs_correction`
may be given up (DOM-07). The states after `ready` are reached by the publisher, in E11.

A published request never goes back to `needs_correction` for a future page (H-03): the request
stays `published` and the page alone « needs correction », carried by its own campaign, a
`CHECK_FAILED` entry of the history and a notification (E11.7a, ADR 0079).

The transitions are data; the database carries no copy of them (a service moves the state).
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from kimoko.core.errors import ErrorCode, KimokoError

__all__ = [
    "TERMINAL_STATES",
    "TRANSITIONS",
    "RequestState",
    "can_transition",
    "is_terminal",
    "require_transition",
]


class RequestState(StrEnum):
    DRAFT = "draft"
    AWAITING_AUTHORIZATION = "awaiting_authorization"
    AUTHORIZED = "authorized"
    CHECKING = "checking"
    NEEDS_CORRECTION = "needs_correction"
    REJECTED = "rejected"
    READY = "ready"
    PUBLISHED = "published"
    SUSPENDED = "suspended"
    WITHDRAWN = "withdrawn"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


_S = RequestState

TRANSITIONS: Final[Mapping[RequestState, frozenset[RequestState]]] = MappingProxyType(
    {
        _S.DRAFT: frozenset({_S.AWAITING_AUTHORIZATION, _S.CANCELLED}),
        _S.AWAITING_AUTHORIZATION: frozenset({_S.AUTHORIZED, _S.CANCELLED}),
        _S.AUTHORIZED: frozenset({_S.CHECKING}),
        _S.CHECKING: frozenset({_S.NEEDS_CORRECTION, _S.REJECTED, _S.READY}),
        # Recheck or human lifting of an `uncertain` result, or give the request up (DOM-07).
        _S.NEEDS_CORRECTION: frozenset({_S.CHECKING, _S.CANCELLED}),
        _S.REJECTED: frozenset(),
        _S.READY: frozenset({_S.PUBLISHED}),
        _S.PUBLISHED: frozenset({_S.SUSPENDED, _S.WITHDRAWN, _S.EXPIRED}),
        _S.SUSPENDED: frozenset({_S.PUBLISHED, _S.WITHDRAWN}),
        _S.WITHDRAWN: frozenset(),
        _S.EXPIRED: frozenset(),
        _S.CANCELLED: frozenset(),
    }
)

TERMINAL_STATES: Final = frozenset(state for state, to in TRANSITIONS.items() if not to)


def can_transition(source: RequestState, target: RequestState) -> bool:
    return target in TRANSITIONS[source]


def require_transition(source: RequestState, target: RequestState) -> None:
    """`PUBLICATION_INVALID_TRANSITION` (409) unless `source` may go to `target`."""
    if not can_transition(source, target):
        raise KimokoError(
            ErrorCode.PUBLICATION_INVALID_TRANSITION,
            extensions={"from": source.value, "to": target.value},
        )


def is_terminal(state: RequestState) -> bool:
    return state in TERMINAL_STATES
