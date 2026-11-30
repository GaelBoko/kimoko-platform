"""The only source of the current time (CLAUDE.md §9.2, H-17).

Production code calls `now()`. Tests freeze or advance time with `use_clock(FrozenClock(...))`.
All instants are timezone-aware UTC datetimes.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    """Server clock, synchronised by NTP on the host (DEPLOYMENT.md §9)."""

    def now(self) -> datetime:
        return datetime.now(UTC)  # noqa: TID251 - the single authorised call (core.clock)


class FrozenClock:
    """Deterministic clock for tests; `advance()` moves it forward explicitly."""

    def __init__(self, instant: datetime) -> None:
        self._instant = _require_utc(instant)

    def now(self) -> datetime:
        return self._instant

    def advance(self, delta: timedelta) -> None:
        self._instant += delta

    def set(self, instant: datetime) -> None:
        self._instant = _require_utc(instant)


def _require_utc(instant: datetime) -> datetime:
    if instant.tzinfo is None or instant.utcoffset() != timedelta(0):
        raise ValueError("Kimoko instants are timezone-aware UTC datetimes")
    return instant.astimezone(UTC)


_SYSTEM = SystemClock()
_current: ContextVar[Clock] = ContextVar("kimoko_clock", default=_SYSTEM)


def now() -> datetime:
    """Current instant, timezone-aware UTC."""
    return _current.get().now()


@contextmanager
def use_clock(clock: Clock) -> Iterator[Clock]:
    """Replace the clock for the current context (tests, replays)."""
    token = _current.set(clock)
    try:
        yield clock
    finally:
        _current.reset(token)
