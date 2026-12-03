"""Default organisation of a member (`GET /me`, API_SPECIFICATION.md §8.1).

H-29 (ADR 0017): nothing stores a preferred organisation in phase 1. The default is computed from
the active memberships: the oldest one, outside the main organisation, in which the member holds
at least one role; failing that, the main organisation. The interface proposes it as the active
organisation (E1.6); the member can always choose another one.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class MembershipSummary:
    organization_id: UUID
    is_main: bool
    joined_at: datetime
    roles: frozenset[str]


def default_organization(memberships: Iterable[MembershipSummary]) -> UUID | None:
    """H-29: oldest active membership with a role outside the main organisation, else the main
    organisation, else None (no active membership at all)."""
    active = list(memberships)
    candidates = sorted(
        (m for m in active if not m.is_main and m.roles),
        key=lambda m: (m.joined_at, m.organization_id),
    )
    if candidates:
        return candidates[0].organization_id
    main = next((m for m in active if m.is_main), None)
    return None if main is None else main.organization_id
