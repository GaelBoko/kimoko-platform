"""Memberships and roles (DATABASE_DESIGN.md §6), read and written under the RLS of the
organisation they belong to."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# LEFT JOIN: an active membership without any role still exists (no permission, but no 404).
_ACTIVE_ROLES = text(
    "SELECT r.role_code FROM app.membership m"
    " LEFT JOIN app.membership_role r"
    "   ON r.membership_id = m.id AND r.organization_id = m.organization_id"
    " WHERE m.organization_id = :org AND m.user_id = :user AND m.revoked_at IS NULL"
)


async def active_roles(
    session: AsyncSession, organization_id: UUID, user_id: UUID
) -> frozenset[str] | None:
    """Role codes of the user's active membership, or None when there is none."""
    rows = (await session.execute(_ACTIVE_ROLES, {"org": organization_id, "user": user_id})).all()
    if not rows:
        return None
    return frozenset(row.role_code for row in rows if row.role_code is not None)


# Reactivates a revoked membership: `kimoko bootstrap` is also the recovery path of the first
# administrator.
_ENSURE_MEMBERSHIP = text(
    "INSERT INTO app.membership (id, organization_id, user_id) VALUES (:id, :org, :user)"
    " ON CONFLICT (organization_id, user_id) DO UPDATE SET revoked_at = NULL"
    " RETURNING id"
)
_GRANT_ROLE = text(
    "INSERT INTO app.membership_role (membership_id, organization_id, role_code, granted_by)"
    " VALUES (:membership, :org, :role, :granted_by) ON CONFLICT DO NOTHING RETURNING role_code"
)
_GRANT_PLATFORM_ROLE = text(
    "INSERT INTO app.platform_role (user_id, role_code, granted_by)"
    " VALUES (:user, :role, :granted_by) ON CONFLICT DO NOTHING RETURNING role_code"
)


async def ensure_membership(
    session: AsyncSession, membership_id: UUID, organization_id: UUID, user_id: UUID
) -> UUID:
    """Id of the user's active membership, created or reactivated if needed."""
    params = {"id": membership_id, "org": organization_id, "user": user_id}
    value = (await session.execute(_ENSURE_MEMBERSHIP, params)).scalar_one()
    if not isinstance(value, UUID):  # pragma: no cover - RETURNING id of a uuid column
        raise TypeError("membership id")
    return value


async def grant_role(
    session: AsyncSession,
    membership_id: UUID,
    organization_id: UUID,
    role_code: str,
    *,
    granted_by: UUID | None,
) -> bool:
    """True when the role was granted by this call, False when the member already held it."""
    params = {
        "membership": membership_id,
        "org": organization_id,
        "role": role_code,
        "granted_by": granted_by,
    }
    return (await session.execute(_GRANT_ROLE, params)).scalar_one_or_none() is not None


async def grant_platform_role(
    session: AsyncSession, user_id: UUID, role_code: str, *, granted_by: UUID | None
) -> bool:
    params = {"user": user_id, "role": role_code, "granted_by": granted_by}
    return (await session.execute(_GRANT_PLATFORM_ROLE, params)).scalar_one_or_none() is not None


@dataclass(frozen=True, slots=True)
class OwnMembership:
    organization_id: UUID
    slug: str
    name: str
    is_main: bool
    joined_at: datetime
    roles: tuple[str, ...]


# Read in the personal scope of the user (H-25, ADR 0013): the RLS policy `own_membership`
# returns the user's memberships only; the explicit `user_id` filter keeps the intent visible.
_OWN_MEMBERSHIPS = text(
    "SELECT m.organization_id, o.slug, o.name, o.is_main, m.created_at AS joined_at,"
    " COALESCE(array_agg(r.role_code ORDER BY r.role_code)"
    "   FILTER (WHERE r.role_code IS NOT NULL), '{}') AS roles"
    " FROM app.membership m"
    " JOIN app.organization o ON o.id = m.organization_id"
    " LEFT JOIN app.membership_role r"
    "   ON r.membership_id = m.id AND r.organization_id = m.organization_id"
    " WHERE m.user_id = :user AND m.revoked_at IS NULL"
    " GROUP BY m.organization_id, o.slug, o.name, o.is_main, m.created_at"
    " ORDER BY m.created_at, m.organization_id"
)
_PLATFORM_ROLES = text(
    "SELECT role_code FROM app.platform_role WHERE user_id = :user ORDER BY role_code"
)


async def own_memberships(session: AsyncSession, user_id: UUID) -> list[OwnMembership]:
    rows = (await session.execute(_OWN_MEMBERSHIPS, {"user": user_id})).all()
    return [
        OwnMembership(
            organization_id=row.organization_id,
            slug=row.slug,
            name=row.name,
            is_main=row.is_main,
            joined_at=row.joined_at,
            roles=tuple(row.roles),
        )
        for row in rows
    ]


async def platform_roles(session: AsyncSession, user_id: UUID) -> tuple[str, ...]:
    rows = (await session.execute(_PLATFORM_ROLES, {"user": user_id})).scalars().all()
    return tuple(str(role) for role in rows)
