"""Facade of module `publication`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E10.1 exposes the pure vocabulary of the module (states, outcomes, severities). E10.2a adds the
resolution of a scope, the options, the request service and its rights rule; the endpoints come
with E10.2b.
"""

from __future__ import annotations

from kimoko.modules.publication.domain.checking import (
    ENGINE_VERSION,
    CheckContext,
    EvaluatedResult,
    Finding,
    Policy,
    PublicationCheck,
    evaluate,
    next_state,
    overall_outcome,
)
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
from kimoko.modules.publication.domain.options import RequestOptions, validate_options
from kimoko.modules.publication.domain.request_state import (
    RequestState,
    can_transition,
    is_terminal,
    require_transition,
)
from kimoko.modules.publication.domain.rules import REGISTRY as CHECK_REGISTRY
from kimoko.modules.publication.domain.scope import (
    ScopeBlock,
    ScopeItem,
    ScopeItemType,
    ScopePage,
    ScopeResolution,
    ScopeWarning,
    resolve_scope,
)
from kimoko.modules.publication.policies import register_policies
from kimoko.modules.publication.services.campaigns import CampaignOutcome, run_campaign
from kimoko.modules.publication.services.requests import (
    PublicationRequestService,
    RequestPage,
    RequestView,
)

__all__ = [
    "CHECK_REGISTRY",
    "CURRENT_DECLARATION_VERSION",
    "ENGINE_VERSION",
    "CampaignOutcome",
    "CheckContext",
    "CheckOutcome",
    "CheckResult",
    "EvaluatedResult",
    "Finding",
    "Policy",
    "PublicationCheck",
    "PublicationRequestService",
    "RequestOptions",
    "RequestPage",
    "RequestState",
    "RequestView",
    "ScopeBlock",
    "ScopeItem",
    "ScopeItemType",
    "ScopePage",
    "ScopeResolution",
    "ScopeWarning",
    "Severity",
    "can_transition",
    "counts_as_success",
    "declaration_key",
    "evaluate",
    "is_ready",
    "is_rejected",
    "is_terminal",
    "next_state",
    "overall_outcome",
    "register_policies",
    "require_declaration",
    "require_transition",
    "resolve_scope",
    "run_campaign",
    "validate_options",
]
