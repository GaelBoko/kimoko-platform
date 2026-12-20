"""The interface of the search (ARCHITECTURE.md §14): `search(request, viewer)`.

The rights of the viewer belong to the backend and are applied inside its own query (INV-4, R21),
never to a result already ranked or counted. The phase 2 hybrid backend and a later OpenSearch one
keep this signature.
"""

from __future__ import annotations

from typing import Protocol

from kimoko.core.security.access import AccessPolicy
from kimoko.modules.search.domain.model import SearchPage, SearchRequest

__all__ = ["SearchBackend"]


class SearchBackend(Protocol):
    async def search(self, request: SearchRequest, viewer: AccessPolicy) -> SearchPage: ...
