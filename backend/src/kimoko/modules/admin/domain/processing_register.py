"""Processing register of an organisation: pure rules (SEC-16, ADR 0096).

A register is a set of activities, one per `name`. The administrator replaces the whole set;
`diff` says what that means row by row.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

__all__ = ["Activity", "RegisterDiff", "diff"]


@dataclass(frozen=True, slots=True)
class Activity:
    name: str
    purpose: str
    legal_basis: str
    data_categories: tuple[str, ...]
    retention: str


@dataclass(frozen=True, slots=True)
class RegisterDiff:
    added: tuple[Activity, ...]
    changed: tuple[Activity, ...]
    removed: tuple[str, ...]  # names

    @property
    def is_empty(self) -> bool:
        return not (self.added or self.changed or self.removed)


def diff(current: Sequence[Activity], wanted: Sequence[Activity]) -> RegisterDiff:
    by_name = {activity.name: activity for activity in current}
    wanted_names = {activity.name for activity in wanted}
    return RegisterDiff(
        added=tuple(a for a in wanted if a.name not in by_name),
        changed=tuple(a for a in wanted if a.name in by_name and by_name[a.name] != a),
        removed=tuple(sorted(name for name in by_name if name not in wanted_names)),
    )
