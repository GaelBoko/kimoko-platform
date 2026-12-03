"""Rules of member management (API_SPECIFICATION.md §8.1, DOMAIN_MODEL.md §2.4; API-05).

Pure: the assignable roles come from the `role` reference table (CLAUDE.md §9.4), read by the
service and passed in.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final
from uuid import UUID

ORG_ADMIN: Final = "org_admin"
VISITOR: Final = "visitor"
# Roles of a later phase stay in the reference table but cannot be granted yet (CLAUDE.md §1.5).
CURRENT_PHASE: Final = 1


@dataclass(frozen=True, slots=True)
class RoleChange:
    granted: frozenset[str]
    revoked: frozenset[str]


def invalid_roles(
    requested: Iterable[str], assignable: frozenset[str], *, main_organization: bool
) -> list[str]:
    """Requested roles that cannot be held in this organisation, in request order.

    `assignable` holds the organisation-scoped roles of the current phase. `visitor` exists
    only in the main organisation (DOMAIN_MODEL.md §2.4: "Organisation principale").
    """
    refused = []
    for role in requested:
        if role not in assignable or (role == VISITOR and not main_organization):
            refused.append(role)
    return refused


def role_change(current: frozenset[str], requested: frozenset[str]) -> RoleChange:
    return RoleChange(granted=requested - current, revoked=current - requested)


def leaves_no_admin(admins: frozenset[UUID], target: UUID, *, target_keeps_admin: bool) -> bool:
    """API-05: True when the change would leave the organisation without an administrator."""
    return target in admins and not target_keeps_admin and admins == {target}
