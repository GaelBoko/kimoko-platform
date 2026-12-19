"""Rules of the chronological view (E8.3): the period and the position a cursor carries."""

from __future__ import annotations

from datetime import date

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.documents.domain.timeline import (
    Period,
    TimelinePosition,
    position_key,
    read_position,
    validate_period,
)


@pytest.mark.parametrize(
    ("start", "end", "bounded"),
    [
        (None, None, False),
        (date(1950, 1, 1), None, True),
        (None, date(1960, 12, 31), True),
        (date(1950, 1, 1), date(1950, 1, 1), True),
        (date(1950, 1, 1), date(1960, 12, 31), True),
    ],
)
def test_a_period_is_open_or_ordered(start: date | None, end: date | None, bounded: bool):
    period = validate_period(start, end)
    assert period == Period(start, end)
    assert period.bounded is bounded


def test_from_after_to_is_refused_on_from():
    with pytest.raises(KimokoError) as refused:
        validate_period(date(1961, 1, 1), date(1960, 12, 31))
    assert refused.value.code is ErrorCode.VALIDATION_ERROR
    assert [e.field for e in refused.value.field_errors] == ["from"]


@pytest.mark.parametrize(
    "position",
    [TimelinePosition(date(1959, 3, 1), 4), TimelinePosition(None, 12)],
)
def test_a_position_survives_its_cursor_key(position: TimelinePosition):
    key = position_key(position)
    assert all(isinstance(part, str) for part in key)
    assert read_position(key) == position


def test_an_undated_position_has_an_empty_date():
    assert position_key(TimelinePosition(None, 3)) == ("", "3")


@pytest.mark.parametrize(
    "after",
    [
        (),
        ("1959-03-01",),
        ("1959-03-01", "4", "x"),
        ("1959-13-01", "4"),
        ("1959-03-01", "quatre"),
        ("1959-03-01", 4),
        (None, "4"),
        ("0", "4"),
    ],
)
def test_anything_else_is_an_invalid_cursor(after: tuple[object, ...]):
    with pytest.raises(KimokoError) as refused:
        read_position(after)
    assert refused.value.code is ErrorCode.INVALID_CURSOR
