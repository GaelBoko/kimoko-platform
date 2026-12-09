"""Pure rules of a page in construction (E4.3; H-07)."""

from __future__ import annotations

from datetime import date

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.ids import new_id
from kimoko.modules.documents.domain.pages import (
    UNDATED,
    moved_positions,
    validate_date,
    validate_labels,
)


def test_a_date_is_undated_or_has_a_start() -> None:
    assert validate_date(None, None, "undated") == UNDATED
    year = validate_date(date(1958, 1, 1), date(1958, 12, 31), "year")
    assert (year.start, year.precision) == (date(1958, 1, 1), "year")
    assert validate_date(date(1958, 1, 1), None, "decade").end is None


@pytest.mark.parametrize(
    ("start", "end", "precision"),
    [
        (date(1958, 1, 1), None, "undated"),
        (None, None, "year"),
        (None, date(1958, 1, 1), "day"),
        (date(1958, 1, 2), date(1958, 1, 1), "day"),
        (date(1958, 1, 1), None, "century"),
    ],
)
def test_an_incoherent_date_is_refused(
    start: date | None, end: date | None, precision: str
) -> None:
    with pytest.raises(KimokoError) as refused:
        validate_date(start, end, precision)
    assert refused.value.code is ErrorCode.VALIDATION_ERROR


def test_labels_are_bounded() -> None:
    validate_labels(title="x" * 500, section_label=None)
    with pytest.raises(KimokoError):
        validate_labels(author_label="x" * 501)


def test_only_the_drafts_that_move_get_a_new_position() -> None:
    first, second, third = new_id(), new_id(), new_id()
    current = {first: 1, second: 4, third: 9}  # gaps are kept: other drafts may hold them
    assert moved_positions(current, [first, third, second]) == {third: 4, second: 9}
    assert moved_positions(current, [first, second, third]) == {}


def test_a_reorder_names_every_draft_exactly_once() -> None:
    first, second = new_id(), new_id()
    current = {first: 1, second: 2}
    for order in ([first], [first, first], [first, second, new_id()], [first, new_id()]):
        with pytest.raises(KimokoError) as refused:
            moved_positions(current, order)
        assert refused.value.code is ErrorCode.REORDER_SET_MISMATCH
