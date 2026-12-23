"""Purge of the cache in front of the public zone, by publication (DEP-09, H-23; ADR 0071).

`public-api` answers with `Surrogate-Key: pub-<publication_id>` (API_SPECIFICATION.md §2); the
publisher asks the internal purge point to forget that key after every change. No cache is
deployed yet (the proxy has none): without `PUBLIC_CACHE_PURGE_URL` the purge is only logged.
A failed purge never undoes a publication: the cache expires by itself (`s-maxage=300`), and the
failure is logged for supervision.
"""

from __future__ import annotations

from typing import Final, Protocol
from uuid import UUID

import httpx
import structlog

__all__ = ["CachePurger", "HttpCachePurger", "NullCachePurger", "cache_purger", "surrogate_key"]

TIMEOUT_SECONDS: Final = 5.0
_log = structlog.get_logger(__name__)


def surrogate_key(publication_id: UUID) -> str:
    return f"pub-{publication_id}"


class CachePurger(Protocol):
    async def purge(self, publication_id: UUID) -> bool:
        """True when the cache confirmed the purge."""
        ...


class NullCachePurger:
    async def purge(self, publication_id: UUID) -> bool:
        _log.info("public_cache_purge_skipped", publication_id=str(publication_id))
        return False


class HttpCachePurger:
    def __init__(self, url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._url = url
        self._transport = transport

    async def purge(self, publication_id: UUID) -> bool:
        key = surrogate_key(publication_id)
        try:
            async with httpx.AsyncClient(
                timeout=TIMEOUT_SECONDS, transport=self._transport
            ) as client:
                response = await client.post(self._url, headers={"Surrogate-Key": key})
        except httpx.HTTPError as error:
            _log.warning(
                "public_cache_purge_failed",
                publication_id=str(publication_id),
                error=type(error).__name__,
            )
            return False
        if not response.is_success:
            _log.warning(
                "public_cache_purge_failed",
                publication_id=str(publication_id),
                status=response.status_code,
            )
            return False
        return True


def cache_purger(url: str | None) -> CachePurger:
    return HttpCachePurger(url) if url else NullCachePurger()
