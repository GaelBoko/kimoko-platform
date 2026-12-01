from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kimoko.core import clock, ids

T0 = datetime(2026, 11, 23, 10, 14, 3, 512_345, tzinfo=UTC)


def test_system_clock_is_utc_aware():
    instant = clock.now()
    assert instant.tzinfo is not None
    assert instant.utcoffset() == timedelta(0)


def test_frozen_clock_is_used_and_restored():
    frozen = clock.FrozenClock(T0)
    with clock.use_clock(frozen):
        assert clock.now() == T0
        frozen.advance(timedelta(seconds=5))
        assert clock.now() == T0 + timedelta(seconds=5)
    assert clock.now() != T0 + timedelta(seconds=5)


def test_frozen_clock_refuses_naive_or_non_utc():
    with pytest.raises(ValueError, match="UTC"):
        clock.FrozenClock(datetime(2026, 1, 1))  # noqa: DTZ001 - deliberately naive
    with pytest.raises(ValueError, match="UTC"):
        clock.FrozenClock(datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=1))))


def test_new_id_is_uuid7_with_clock_timestamp():
    # A fresh generator: the shared one never goes back in time (monotonic by design).
    with clock.use_clock(clock.FrozenClock(T0)), ids.use_id_generator(ids.SecureIdGenerator()):
        value = ids.new_id()
    assert ids.is_uuid7(value)
    assert value.int >> 80 == int(T0.timestamp() * 1000)


def test_ids_strictly_increase_within_one_millisecond():
    with clock.use_clock(clock.FrozenClock(T0)), ids.use_id_generator(ids.SecureIdGenerator()):
        values = [ids.new_id() for _ in range(5000)]  # beyond the 12-bit counter
    assert values == sorted(values)
    assert len(set(values)) == len(values)


def test_ids_keep_order_when_clock_moves_back():
    frozen = clock.FrozenClock(T0)
    with clock.use_clock(frozen):
        first = ids.new_id()
        frozen.set(T0 - timedelta(seconds=1))
        second = ids.new_id()
    assert second > first


def test_deterministic_generator_repeats_with_same_seed():
    def run() -> list[str]:
        with (
            clock.use_clock(clock.FrozenClock(T0)),
            ids.use_id_generator(ids.DeterministicIdGenerator(seed=7)),
        ):
            return [str(ids.new_id()) for _ in range(3)]

    assert run() == run()


# Hypothesis bounds are naive by design; the test attaches UTC.
@given(st.datetimes(min_value=datetime(1980, 1, 1), max_value=datetime(2200, 1, 1)))  # noqa: DTZ001
def test_uuid7_order_follows_time(naive: datetime):
    instant = naive.replace(tzinfo=UTC)
    later = instant + timedelta(milliseconds=1)
    with ids.use_id_generator(ids.DeterministicIdGenerator()):
        with clock.use_clock(clock.FrozenClock(instant)):
            a = ids.new_id()
        with clock.use_clock(clock.FrozenClock(later)):
            b = ids.new_id()
    assert ids.is_uuid7(a)
    assert a < b
