"""Facade of module `provenance`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E4.5a: sources; E4.5b: trust and its history. `provenance` knows nothing of documents: the caller
checks the rights and gives the visible blocks (`documents`, a higher layer).
"""

from __future__ import annotations

from kimoko.modules.provenance.domain.sources import (
    MAX_SOURCES_PER_BLOCK,
    NewSource,
    check_source_type,
    invalid_field,
    validate_locator,
    validate_source,
)
from kimoko.modules.provenance.domain.trust import (
    DECIDED_LEVELS,
    EXAMINER_ROLES,
    INITIAL_LEVEL,
    LEVELS,
    MAX_REASON,
    MIN_REASON,
    STATUSES,
    roles_allowed,
)
from kimoko.modules.provenance.repositories import sources, trust
from kimoko.modules.provenance.repositories.sources import LinkedSource, SourceRecord
from kimoko.modules.provenance.repositories.trust import StatusChange

__all__ = [
    "DECIDED_LEVELS",
    "EXAMINER_ROLES",
    "INITIAL_LEVEL",
    "LEVELS",
    "MAX_REASON",
    "MAX_SOURCES_PER_BLOCK",
    "MIN_REASON",
    "STATUSES",
    "LinkedSource",
    "NewSource",
    "SourceRecord",
    "StatusChange",
    "check_source_type",
    "invalid_field",
    "roles_allowed",
    "sources",
    "trust",
    "validate_locator",
    "validate_source",
]
