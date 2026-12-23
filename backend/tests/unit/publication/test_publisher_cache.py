"""Purge of the public cache by publication (E11.3a, DEP-09, ADR 0071).

The purge never raises: a failure is logged and the cache expires by itself (`s-maxage=300`).
"""

from __future__ import annotations

from uuid import UUID

import httpx

from kimoko.modules.publication.publisher.cache import (
    HttpCachePurger,
    NullCachePurger,
    cache_purger,
    surrogate_key,
)

PUBLICATION = UUID("0193a1b2-0000-7000-8000-0000000000b1")
URL = "http://proxy.internal:2019/purge"


def test_the_surrogate_key_is_the_one_public_api_sends():
    assert surrogate_key(PUBLICATION) == f"pub-{PUBLICATION}"


async def test_without_a_cache_the_purge_is_only_logged():
    assert await NullCachePurger().purge(PUBLICATION) is False


async def test_the_purge_posts_the_surrogate_key_to_the_purge_point():
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(204)

    purger = HttpCachePurger(URL, transport=httpx.MockTransport(answer))
    assert await purger.purge(PUBLICATION) is True
    assert len(seen) == 1
    assert seen[0].method == "POST"
    assert str(seen[0].url) == URL
    assert seen[0].headers["Surrogate-Key"] == f"pub-{PUBLICATION}"
    assert seen[0].content == b""  # identifiers only, no content


async def test_a_refused_purge_answers_false_without_raising():
    purger = HttpCachePurger(URL, transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    assert await purger.purge(PUBLICATION) is False


async def test_an_unreachable_purge_point_answers_false_without_raising():
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    purger = HttpCachePurger(URL, transport=httpx.MockTransport(fail))
    assert await purger.purge(PUBLICATION) is False


async def test_a_timeout_answers_false_without_raising():
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    purger = HttpCachePurger(URL, transport=httpx.MockTransport(slow))
    assert await purger.purge(PUBLICATION) is False


def test_the_purger_follows_the_configuration():
    assert isinstance(cache_purger(None), NullCachePurger)
    assert isinstance(cache_purger(""), NullCachePurger)
    assert isinstance(cache_purger(URL), HttpCachePurger)
