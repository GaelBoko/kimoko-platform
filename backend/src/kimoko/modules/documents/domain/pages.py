"""Rules of a page in construction (DOMAIN_MODEL.md §6.1, §9.3, §9.4; H-07; pure: no I/O).

A draft has an optional date (`undated`, or a start with its precision) and a place among the
drafts of its document. Reordering permutes the places already held by the drafts the caller sees:
the others keep theirs, and only the pages that move are written (and change of ETag).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final
from uuid import UUID

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

__all__ = ["UNDATED", "PageDate", "moved_positions", "validate_date", "validate_labels"]

PRECISIONS: Final = frozenset({"day", "month", "year", "decade", "undated"})
MAX_LABEL: Final = 500


@dataclass(frozen=True, slots=True)
class PageDate:
    start: date | None
    end: date | None
    precision: str


UNDATED: Final = PageDate(None, None, "undated")


def _invalid(field: str) -> KimokoError:
    return KimokoError(
        ErrorCode.VALIDATION_ERROR, field_errors=[FieldError(field, "INVALID", "invalid")]
    )


def validate_date(start: date | None, end: date | None, precision: str) -> PageDate:
    if precision not in PRECISIONS:
        raise _invalid("date.precision")
    if precision == "undated":
        if start is not None or end is not None:
            raise _invalid("date.precision")
        return UNDATED
    if start is None:
        raise _invalid("date.start")
    if end is not None and end < start:
        raise _invalid("date.end")
    return PageDate(start, end, precision)


def validate_labels(**labels: str | None) -> None:
    """`title`, `section_label`, `author_label`: free texts of the author, only bounded."""
    for name, value in labels.items():
        if value is not None and len(value) > MAX_LABEL:
            raise _invalid(name)


def moved_positions(current: Mapping[UUID, int], new_order: Sequence[UUID]) -> dict[UUID, int]:
    """New positions of the drafts that move; `new_order` names every draft of `current` once."""
    if len(new_order) != len(current) or set(new_order) != set(current):
        raise KimokoError(ErrorCode.REORDER_SET_MISMATCH)
    places = zip(new_order, sorted(current.values()), strict=True)
    return {page_id: place for page_id, place in places if current[page_id] != place}
