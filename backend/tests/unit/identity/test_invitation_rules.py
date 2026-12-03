"""Rules of invitations (H-28, ADR 0016)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from kimoko.modules.identity.domain.invitations import (
    DEFAULT_TTL_DAYS,
    TTL_SETTING,
    expires_at,
    normalize_email,
    ttl_days,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Awa.Diallo@Example.ORG ", "awa.diallo@example.org"),
        ("a@b.cg", "a@b.cg"),
        ("sans-arobase.example.org", None),
        ("deux@@example.org", None),
        ("espace dans@example.org", None),
        ("pas-de-domaine@example", None),
        ("", None),
        ("a@" + "b" * 250 + ".org", None),
    ],
)
def test_normalize_email(raw: str, expected: str | None):
    assert normalize_email(raw) == expected


@pytest.mark.parametrize(
    ("settings", "days"),
    [
        ({}, DEFAULT_TTL_DAYS),
        ({TTL_SETTING: 3}, 3),
        ({TTL_SETTING: 90}, 90),
        ({TTL_SETTING: 0}, DEFAULT_TTL_DAYS),
        ({TTL_SETTING: 91}, DEFAULT_TTL_DAYS),
        ({TTL_SETTING: "7"}, DEFAULT_TTL_DAYS),
        ({TTL_SETTING: True}, DEFAULT_TTL_DAYS),
        ({TTL_SETTING: 7.5}, DEFAULT_TTL_DAYS),
    ],
)
def test_ttl_comes_from_the_settings_within_bounds(settings: dict[str, object], days: int):
    assert ttl_days(settings) == days


def test_default_deadline_is_fourteen_days():
    now = datetime(2026, 12, 3, 12, tzinfo=UTC)
    assert expires_at(now, {}) == now + timedelta(days=14)
