"""Facade of module `publication`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E10.1 exposes the pure vocabulary of the module (states, outcomes, severities); the services and
the endpoints come with E10.2 and after.
"""

from __future__ import annotations

from kimoko.modules.publication.domain.checks import (
    CheckOutcome,
    CheckResult,
    Severity,
    counts_as_success,
    is_ready,
    is_rejected,
)
from kimoko.modules.publication.domain.declaration import (
    CURRENT_DECLARATION_VERSION,
    declaration_key,
    require_declaration,
)
from kimoko.modules.publication.domain.request_state import (
    RequestState,
    can_transition,
    is_terminal,
    require_transition,
)

__all__ = [
    "CURRENT_DECLARATION_VERSION",
    "CheckOutcome",
    "CheckResult",
    "RequestState",
    "Severity",
    "can_transition",
    "counts_as_success",
    "declaration_key",
    "is_ready",
    "is_rejected",
    "is_terminal",
    "require_declaration",
    "require_transition",
]
