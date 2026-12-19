"""The chronological view of a document (API_SPECIFICATION.md §8.2, E8.3; P8 on the private side;
pure: no I/O).

Archived pages only: never a draft, and withdrawn pages stay out until E12 shows them with their
mention (H-02). Dated pages come first, by `page_date_start` then number; undated pages follow by
number, in the same paginated flow. A period (`from`, `to`, both optional) keeps the dated pages
whose own period overlaps it and leaves the undated ones out.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

__all__ = ["Period", "TimelinePosition", "position_key", "read_position", "validate_period"]


@dataclass(frozen=True, slots=True)
class Period:
    start: date | None  # `from`
    end: date | None  # `to`

    @property
    def bounded(self) -> bool:
        return self.start is not None or self.end is not None


@dataclass(frozen=True, slots=True)
class TimelinePosition:
    """Where a page stands in the flow: its start date (`None` when undated) and its number."""

    start: date | None
    number: int


def validate_period(start: date | None, end: date | None) -> Period:
    if start is not None and end is not None and start > end:
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("from", "INVALID", "invalid")]
        )
    return Period(start, end)


def position_key(position: TimelinePosition) -> tuple[str, str]:
    """What a cursor carries: the ISO start date (empty when undated) and the number."""
    start = "" if position.start is None else position.start.isoformat()
    return start, str(position.number)


def read_position(after: tuple[object, ...]) -> TimelinePosition:
    """The inverse of `position_key`; anything else is `INVALID_CURSOR`."""
    try:
        start, number = after
        if not isinstance(start, str) or not isinstance(number, str):
            raise ValueError
        return TimelinePosition(date.fromisoformat(start) if start else None, int(number))
    except ValueError:
        raise KimokoError(ErrorCode.INVALID_CURSOR) from None
