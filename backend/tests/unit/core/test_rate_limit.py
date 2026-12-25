"""`core.rate_limit` (E11.4a, ADR 0074): fixed window per address, `429` with `Retry-After`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI

from kimoko.core.clock import FrozenClock, use_clock
from kimoko.core.problem_handlers import install_problem_handlers
from kimoko.core.rate_limit import (
    FixedWindowLimiter,
    Rate,
    RateLimitMiddleware,
    RateRule,
    parse_rate,
)

T0 = datetime(2026, 12, 25, 10, 0, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("60/minute/ip", Rate(60, 60)), ("5/hour/ip", Rate(5, 3600)), ("1/second", Rate(1, 1))],
)
def test_rates_are_parsed(value, expected):
    assert parse_rate(value) == expected


@pytest.mark.parametrize("value", ["0/minute", "x/minute", "5/week", "5/minute/user", ""])
def test_invalid_rates_are_refused(value):
    with pytest.raises(ValueError, match="expected"):
        parse_rate(value)


def test_the_window_counts_each_address_apart_and_resets():
    limiter = FixedWindowLimiter(Rate(2, 60))
    with use_clock(FrozenClock(T0 + timedelta(seconds=15))) as clock:
        assert limiter.hit("a") is None
        assert limiter.hit("a") is None
        assert limiter.hit("a") == 45  # seconds to the end of the minute
        assert limiter.hit("b") is None  # another address has its own count
        clock.advance(timedelta(seconds=45))  # next window
        assert limiter.hit("a") is None


def _app(rule: RateRule) -> FastAPI:
    app = FastAPI()
    install_problem_handlers(app)

    @app.get("/public/v1/x")
    async def x() -> dict[str, str]:
        return {"ok": "yes"}

    @app.get("/other")
    async def other() -> dict[str, str]:
        return {"ok": "yes"}

    app.add_middleware(RateLimitMiddleware, rules=[rule])
    return app


async def test_over_the_limit_answers_429_problem_with_retry_after():
    app = _app(RateRule("/public/v1", FixedWindowLimiter(Rate(1, 60))))
    transport = httpx.ASGITransport(app=app, client=("203.0.113.7", 1234))
    with use_clock(FrozenClock(T0)):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            first = await client.get("/public/v1/x")
            second = await client.get("/public/v1/x")
            outside = await client.get("/other")  # matches no rule: never counted
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.headers["Retry-After"] == "60"
    assert second.headers["content-type"].startswith("application/problem+json")
    assert second.json()["code"] == "RATE_LIMITED"
    assert outside.status_code == 200


async def test_a_method_outside_the_rule_is_not_counted():
    rule = RateRule("/public/v1", FixedWindowLimiter(Rate(1, 60)), methods=frozenset({"POST"}))
    transport = httpx.ASGITransport(app=_app(rule))
    with use_clock(FrozenClock(T0)):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            statuses = [(await client.get("/public/v1/x")).status_code for _ in range(3)]
    assert statuses == [200, 200, 200]
