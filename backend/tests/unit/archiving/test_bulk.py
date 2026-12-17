"""Order of a grouped selection (E5.6, ADR 0036)."""

from __future__ import annotations

import pytest

from kimoko.modules.archiving.domain.bulk import in_display_order


@pytest.mark.parametrize(
    "pages",
    [
        [(True, 1)],
        [(True, 1), (True, 2), (True, 3)],
        [(True, 1), (True, 3), (True, 4)],  # gaps are allowed
        [(False, 1), (False, 2), (True, 1)],  # an interrupted run sent again
    ],
)
def test_a_selection_that_follows_the_screen_is_accepted(pages: list[tuple[bool, int]]):
    assert in_display_order(pages)


@pytest.mark.parametrize(
    "pages",
    [
        [(True, 2), (True, 1)],
        [(True, 1), (True, 1)],  # twice the same page
        [(True, 1), (False, 1)],  # an archived page comes before every draft
        [(False, 2), (False, 1)],
    ],
)
def test_any_other_order_is_refused(pages: list[tuple[bool, int]]):
    assert not in_display_order(pages)
