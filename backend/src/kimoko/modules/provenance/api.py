"""Facade of module `provenance`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E4.5a: sources and their links to blocks. `provenance` knows nothing of documents: the caller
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
from kimoko.modules.provenance.repositories import sources
from kimoko.modules.provenance.repositories.sources import LinkedSource, SourceRecord

__all__ = [
    "MAX_SOURCES_PER_BLOCK",
    "LinkedSource",
    "NewSource",
    "SourceRecord",
    "check_source_type",
    "invalid_field",
    "sources",
    "validate_locator",
    "validate_source",
]
