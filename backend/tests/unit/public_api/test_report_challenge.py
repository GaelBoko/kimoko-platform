"""The anti-robot token of the report form (API-18; E12.2a, ADR 0086)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest

from kimoko.core.clock import FrozenClock, use_clock
from kimoko.public_api.report_challenge import (
    MAX_AGE_SECONDS,
    MIN_AGE_SECONDS,
    ReportChallenges,
)

KEY = b"a" * 32
OTHER = b"b" * 32


@pytest.fixture
def frozen() -> Iterator[FrozenClock]:
    with use_clock(FrozenClock(datetime(2026, 12, 27, 12, 0, tzinfo=UTC))) as clock:
        yield clock


def test_a_token_is_spent_once_within_its_window(frozen: FrozenClock) -> None:
    challenges = ReportChallenges([KEY])
    token = challenges.issue()
    frozen.advance(timedelta(seconds=MIN_AGE_SECONDS))
    assert challenges.spend(token)
    assert not challenges.spend(token)


def test_a_token_too_young_or_too_old_is_refused(frozen: FrozenClock) -> None:
    challenges = ReportChallenges([KEY])
    young = challenges.issue()
    frozen.advance(timedelta(seconds=MIN_AGE_SECONDS - 1))
    assert not challenges.spend(young)
    old = challenges.issue()
    frozen.advance(timedelta(seconds=MAX_AGE_SECONDS + 1))
    assert not challenges.spend(old)


def test_a_young_token_refused_may_be_spent_later(frozen: FrozenClock) -> None:
    """A refusal does not burn the nonce: the person who sent too fast may send again."""
    challenges = ReportChallenges([KEY])
    token = challenges.issue()
    assert not challenges.spend(token)
    frozen.advance(timedelta(seconds=MIN_AGE_SECONDS))
    assert challenges.spend(token)


def test_a_forged_or_malformed_token_is_refused(frozen: FrozenClock) -> None:
    challenges = ReportChallenges([KEY])
    forged = ReportChallenges([OTHER]).issue()
    frozen.advance(timedelta(seconds=MIN_AGE_SECONDS))
    assert not challenges.spend(forged)
    for bad in ("", "pas-un-jeton", "%%%", challenges.issue()[:-2]):
        assert not challenges.spend(bad)


def test_the_keys_rotate(frozen: FrozenClock) -> None:
    token = ReportChallenges([OTHER]).issue()
    frozen.advance(timedelta(seconds=MIN_AGE_SECONDS))
    assert ReportChallenges([KEY, OTHER]).spend(token)  # signed by the old key, still accepted


def test_a_short_key_is_refused() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        ReportChallenges([b"short"])
    with pytest.raises(ValueError, match="32 bytes"):
        ReportChallenges([])
