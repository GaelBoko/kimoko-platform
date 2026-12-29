"""Memberships and roles (DATABASE_DESIGN.md §6), read and written under the RLS of the
organisation they belong to."""

from __future__ import annotations

from collections.abc import Sequence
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


@dataclass(frozen=True, slots=True)
class MemberRecord:
    user_id: UUID
    display_name: str
    email: str
    joined_at: datetime
    roles: tuple[str, ...]


# Members of the active organisation (E1.5d), under its RLS: rights are applied in the query,
# before the keyset condition and the limit (INV-4). Keyset on (joined_at, user_id).
_MEMBERS = text(
    "SELECT m.user_id, u.display_name, u.email, m.created_at AS joined_at,"
    " COALESCE(array_agg(r.role_code ORDER BY r.role_code)"
    "   FILTER (WHERE r.role_code IS NOT NULL), '{}') AS roles"
    " FROM app.membership m"
    " JOIN app.app_user u ON u.id = m.user_id"
    " LEFT JOIN app.membership_role r"
    "   ON r.membership_id = m.id AND r.organization_id = m.organization_id"
    " WHERE m.organization_id = :org AND m.revoked_at IS NULL"
    "   AND (CAST(:after_at AS timestamptz) IS NULL"
    "        OR (m.created_at, m.user_id) > (CAST(:after_at AS timestamptz), :after_user))"
    " GROUP BY m.id, m.user_id, u.display_name, u.email, m.created_at"
    " ORDER BY m.created_at, m.user_id"
    " LIMIT :limit"
)


async def members(
    session: AsyncSession,
    organization_id: UUID,
    *,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[MemberRecord]:
    params = {
        "org": organization_id,
        "after_at": after[0] if after else None,
        "after_user": after[1] if after else None,
        "limit": limit,
    }
    rows = (await session.execute(_MEMBERS, params)).all()
    return [
        MemberRecord(
            user_id=row.user_id,
            display_name=row.display_name,
            email=row.email,
            joined_at=row.joined_at,
            roles=tuple(row.roles),
        )
        for row in rows
    ]


# --- Member management (E1.5d2) ------------------------------------------------------------

# One lock per organisation, held until the end of the transaction: two concurrent changes of
# administrators are serialised, so the last administrator can never be removed twice (API-05).
# An advisory lock needs no privilege on the tables (app_rw cannot lock `organization` rows).
_LOCK_MEMBERS = text(
    "SELECT pg_advisory_xact_lock("
    "  hashtextextended('kimoko.members:' || CAST(CAST(:org AS uuid) AS text), 0))"
)
_ASSIGNABLE_ROLES = text(
    "SELECT code FROM app.role WHERE scope = 'organization' AND available_from_phase <= :phase"
)
_ACTIVE_MEMBERSHIP = text(
    "SELECT m.id, COALESCE(array_agg(r.role_code) FILTER (WHERE r.role_code IS NOT NULL), '{}')"
    "   AS roles"
    " FROM app.membership m"
    " LEFT JOIN app.membership_role r"
    "   ON r.membership_id = m.id AND r.organization_id = m.organization_id"
    " WHERE m.organization_id = :org AND m.user_id = :user AND m.revoked_at IS NULL"
    " GROUP BY m.id"
)
_ADMINS = text(
    "SELECT m.user_id FROM app.membership m"
    " JOIN app.membership_role r"
    "   ON r.membership_id = m.id AND r.organization_id = m.organization_id"
    " WHERE m.organization_id = :org AND m.revoked_at IS NULL AND r.role_code = ANY(:roles)"
)
_REVOKE_ROLES = text(
    "DELETE FROM app.membership_role"
    " WHERE membership_id = :membership AND organization_id = :org"
    "   AND role_code = ANY(CAST(:roles AS text[]))"
)
_REVOKE_ALL_ROLES = text(
    "DELETE FROM app.membership_role WHERE membership_id = :membership AND organization_id = :org"
)
_REVOKE_MEMBERSHIP = text(
    "UPDATE app.membership SET revoked_at = :at WHERE id = :membership AND organization_id = :org"
)


@dataclass(frozen=True, slots=True)
class ActiveMembership:
    id: UUID
    roles: frozenset[str]


async def lock_members(session: AsyncSession, organization_id: UUID) -> None:
    await session.execute(_LOCK_MEMBERS, {"org": organization_id})


async def assignable_roles(session: AsyncSession, phase: int) -> frozenset[str]:
    rows = (await session.execute(_ASSIGNABLE_ROLES, {"phase": phase})).scalars().all()
    return frozenset(str(code) for code in rows)


async def active_membership(
    session: AsyncSession, organization_id: UUID, user_id: UUID
) -> ActiveMembership | None:
    params = {"org": organization_id, "user": user_id}
    row = (await session.execute(_ACTIVE_MEMBERSHIP, params)).one_or_none()
    return None if row is None else ActiveMembership(id=row.id, roles=frozenset(row.roles))


async def administrators(
    session: AsyncSession, organization_id: UUID, roles: frozenset[str] = frozenset({"org_admin"})
) -> frozenset[UUID]:
    """The active members holding one of `roles` (by default `org_admin`)."""
    params = {"org": organization_id, "roles": sorted(roles)}
    rows = (await session.execute(_ADMINS, params)).scalars().all()
    return frozenset(rows)


_ROLE_HOLDERS = text(
    "SELECT m.user_id FROM app.membership m"
    " JOIN app.membership_role r"
    "   ON r.membership_id = m.id AND r.organization_id = m.organization_id"
    " WHERE m.organization_id = :org AND m.revoked_at IS NULL AND r.role_code = :role"
)


async def role_holders(session: AsyncSession, organization_id: UUID, role: str) -> frozenset[UUID]:
    """The active members of the organisation who hold `role`."""
    params = {"org": organization_id, "role": role}
    rows = (await session.execute(_ROLE_HOLDERS, params)).scalars().all()
    return frozenset(rows)


async def revoke_roles(
    session: AsyncSession, membership_id: UUID, organization_id: UUID, roles: frozenset[str]
) -> None:
    params = {"membership": membership_id, "org": organization_id, "roles": sorted(roles)}
    await session.execute(_REVOKE_ROLES, params)


async def revoke_membership(
    session: AsyncSession, membership_id: UUID, organization_id: UUID, at: datetime
) -> None:
    """The membership is kept (history), its roles are removed: a later invitation starts
    from no role."""
    params = {"membership": membership_id, "org": organization_id}
    await session.execute(_REVOKE_ALL_ROLES, params)
    await session.execute(_REVOKE_MEMBERSHIP, {**params, "at": at})


async def member(session: AsyncSession, organization_id: UUID, user_id: UUID) -> MemberRecord:
    """One active member, as listed by `members` (called after a change, it exists)."""
    row = (await session.execute(_MEMBER, {"org": organization_id, "user": user_id})).one()
    return MemberRecord(
        user_id=row.user_id,
        display_name=row.display_name,
        email=row.email,
        joined_at=row.joined_at,
        roles=tuple(row.roles),
    )


_MEMBER = text(
    "SELECT m.user_id, u.display_name, u.email, m.created_at AS joined_at,"
    " COALESCE(array_agg(r.role_code ORDER BY r.role_code)"
    "   FILTER (WHERE r.role_code IS NOT NULL), '{}') AS roles"
    " FROM app.membership m"
    " JOIN app.app_user u ON u.id = m.user_id"
    " LEFT JOIN app.membership_role r"
    "   ON r.membership_id = m.id AND r.organization_id = m.organization_id"
    " WHERE m.organization_id = :org AND m.user_id = :user AND m.revoked_at IS NULL"
    " GROUP BY m.user_id, u.display_name, u.email, m.created_at"
)


# Guests of a document (E4.6): who is an active member, and the names of those already invited.
_ACTIVE_MEMBER = text(
    "SELECT m.user_id FROM app.membership m JOIN app.app_user u ON u.id = m.user_id"
    " WHERE m.organization_id = :org AND m.revoked_at IS NULL"
    " AND (m.user_id = CAST(:user AS uuid) OR lower(u.email) = CAST(:email AS text))"
    " ORDER BY m.created_at, m.user_id LIMIT 1"
)
_NAMES = text(
    "SELECT m.user_id, u.display_name FROM app.membership m"
    " JOIN app.app_user u ON u.id = m.user_id"
    " WHERE m.organization_id = :org AND m.user_id = ANY(:users)"
)


async def find_active_member(
    session: AsyncSession, organization_id: UUID, *, user_id: UUID | None, email: str | None
) -> UUID | None:
    params = {
        "org": organization_id,
        "user": user_id,
        "email": None if email is None else email.strip().lower(),
    }
    found: UUID | None = (await session.execute(_ACTIVE_MEMBER, params)).scalar_one_or_none()
    return found


async def display_names(
    session: AsyncSession, organization_id: UUID, user_ids: Sequence[UUID]
) -> dict[UUID, str]:
    params = {"org": organization_id, "users": list(user_ids)}
    rows = await session.execute(_NAMES, params)
    return {row[0]: row[1] for row in rows.all()}
