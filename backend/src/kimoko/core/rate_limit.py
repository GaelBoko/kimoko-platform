"""Application rate limiting (API_SPECIFICATION.md §2, §10.4; ADR 0074).

A fixed window counted in the memory of the process: no shared store (no Redis, CLAUDE.md §5).
With several instances of a service each one counts on its own, so the effective limit is
multiplied by the number of instances (ADR 0074). The client is the address seen by uvicorn:
behind the proxy, `FORWARDED_ALLOW_IPS` lets uvicorn take it from `X-Forwarded-For`.

Over the limit: `429 RATE_LIMITED` with `Retry-After` (seconds to the end of the window). The
counters hold an address and a number only, never a path or a query (DEP-10).
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from kimoko.core import clock
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.problem_handlers import problem_response

__all__ = ["FixedWindowLimiter", "Rate", "RateLimitMiddleware", "RateRule", "parse_rate"]

_PERIODS: Final = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}
_RATE: Final = re.compile(r"^(\d+)/(second|minute|hour|day)(/ip)?$")
_SWEEP_EVERY: Final = 10_000  # entries; expired windows are dropped past this size


@dataclass(frozen=True, slots=True)
class Rate:
    count: int
    period_seconds: int


def parse_rate(value: str) -> Rate:
    """`<count>/<second|minute|hour|day>[/ip]` (`RateLimits`, always per address here)."""
    found = _RATE.fullmatch(value)
    if found is None or int(found.group(1)) < 1:
        raise ValueError("expected <count>/<second|minute|hour|day>[/ip]")
    return Rate(int(found.group(1)), _PERIODS[found.group(2)])


class FixedWindowLimiter:
    def __init__(self, rate: Rate) -> None:
        self._rate = rate
        self._windows: dict[str, tuple[int, int]] = {}  # client -> (window start, count)

    def hit(self, client: str) -> int | None:
        """None when allowed; otherwise the seconds until the window ends."""
        now = clock.now().timestamp()
        period = self._rate.period_seconds
        start = int(now // period) * period
        if len(self._windows) >= _SWEEP_EVERY:
            self._windows = {k: v for k, v in self._windows.items() if v[0] == start}
        window, count = self._windows.get(client, (start, 0))
        if window != start:
            count = 0
        if count >= self._rate.count:
            return max(1, math.ceil(start + period - now))
        self._windows[client] = (start, count + 1)
        return None


@dataclass(frozen=True, slots=True)
class RateRule:
    """Requests whose path starts with `prefix` and whose method is in `methods`."""

    prefix: str
    limiter: FixedWindowLimiter
    methods: frozenset[str] = frozenset({"GET", "HEAD"})


class RateLimitMiddleware:
    """The first matching rule counts the request; a request matching no rule is not counted."""

    def __init__(self, app: ASGIApp, rules: Sequence[RateRule]) -> None:
        self._app = app
        self._rules = tuple(rules)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        path, method = scope.get("path", ""), scope.get("method", "")
        rule = next(
            (r for r in self._rules if path.startswith(r.prefix) and method in r.methods), None
        )
        if rule is not None:
            client = scope.get("client")
            retry_after = rule.limiter.hit(client[0] if client else "unknown")
            if retry_after is not None:
                error = KimokoError(ErrorCode.RATE_LIMITED, extensions={"retry_after": retry_after})
                await problem_response(Request(scope), error)(scope, receive, send)
                return
        await self._app(scope, receive, send)
