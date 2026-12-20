"""Facade of module `search`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E9.1: `SearchBackend` and its PostgreSQL implementation, with the request and result types.
"""

from __future__ import annotations

from kimoko.modules.search.domain.model import (
    BlockKind,
    Highlight,
    RankPosition,
    SearchFilters,
    SearchHit,
    SearchPage,
    SearchRequest,
    SearchState,
    validate_text,
)
from kimoko.modules.search.services.backend import SearchBackend
from kimoko.modules.search.services.postgres_fts import PostgresFtsBackend

__all__ = [
    "BlockKind",
    "Highlight",
    "PostgresFtsBackend",
    "RankPosition",
    "SearchBackend",
    "SearchFilters",
    "SearchHit",
    "SearchPage",
    "SearchRequest",
    "SearchState",
    "validate_text",
]
