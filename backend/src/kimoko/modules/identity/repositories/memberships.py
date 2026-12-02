"""Active memberships and their roles (DATABASE_DESIGN.md §6), read under the RLS of the
organisation they belong to."""

from __future__ import annotations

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
