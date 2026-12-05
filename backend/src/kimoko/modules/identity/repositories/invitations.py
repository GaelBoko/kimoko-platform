"""Invitations (DATABASE_DESIGN.md §6; H-28, ADR 0016).

Written under the RLS of the inviting organisation; read by the invited person in their
personal scope (policy `own_invitation`, H-25). Expired invitations are never returned; the
daily `identity.cleanup_invitations` deletes the pending ones past their deadline (E2.4b).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CursorResult, Row, text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class InvitationRecord:
    id: UUID
    organization_id: UUID
    email: str
    roles: tuple[str, ...]
    expires_at: datetime
    invited_by: UUID | None


@dataclass(frozen=True, slots=True)
class OwnInvitation:
    id: UUID
    organization_id: UUID
    slug: str
    name: str
    is_main: bool
    roles: tuple[str, ...]
    expires_at: datetime


# Inviting the same address again refreshes the pending invitation (same id), expired or not:
# new roles, new subject if the account was recreated, new deadline.
_UPSERT_PENDING = text(
    "INSERT INTO app.invitation"
    " (id, organization_id, email, subject, roles, invited_by, created_at, expires_at)"
    " VALUES (:id, :org, :email, :subject, CAST(:roles AS text[]), :invited_by, :now, :expires)"
    " ON CONFLICT (organization_id, email) WHERE status = 'pending' DO UPDATE SET"
    "   subject = EXCLUDED.subject, roles = EXCLUDED.roles,"
    "   invited_by = EXCLUDED.invited_by, expires_at = EXCLUDED.expires_at"
    " RETURNING id, organization_id, email, roles, expires_at, invited_by"
)
# Matched on the account (subject) and on the address: either one means "already a member".
_ACTIVE_MEMBER = text(
    "SELECT EXISTS (SELECT 1 FROM app.membership m JOIN app.app_user u ON u.id = m.user_id"
    " WHERE m.organization_id = :org AND m.revoked_at IS NULL"
    "   AND (u.keycloak_sub = :subject OR lower(u.email) = :email))"
)
_OWN_PENDING = text(
    "SELECT i.id, i.organization_id, o.slug, o.name, o.is_main, i.roles, i.expires_at"
    " FROM app.invitation i JOIN app.organization o ON o.id = i.organization_id"
    " WHERE i.status = 'pending' AND i.expires_at > :now"
    "   AND i.subject = (SELECT keycloak_sub FROM app.app_user WHERE id = :user)"
    "   AND (CAST(:id AS uuid) IS NULL OR i.id = CAST(:id AS uuid))"
    " ORDER BY i.created_at, i.id"
)
# In the organisation of the invitation; the row lock serialises two concurrent acceptances.
_LOCK_PENDING = text(
    "SELECT id, organization_id, email, roles, expires_at, invited_by FROM app.invitation"
    " WHERE id = :id AND organization_id = :org AND status = 'pending' AND expires_at > :now"
    "   AND subject = :subject"
    " FOR UPDATE"
)
_MARK_ACCEPTED = text(
    "UPDATE app.invitation SET status = 'accepted', accepted_at = :at, accepted_by = :user"
    " WHERE id = :id AND organization_id = :org"
)

# Pending and past the deadline only: `trg_invitation_purge_only` refuses anything else, and
# compares with the database time: both bounds keep a skewed application clock harmless.
# Worker, organisation scope without user (E2.6c): the address and the organisation's name.
_FOR_EMAIL = text(
    "SELECT i.email, i.subject, i.expires_at, o.name FROM app.invitation i"
    " JOIN app.organization o ON o.id = i.organization_id"
    " WHERE i.id = :id AND i.organization_id = :org AND i.status = 'pending'"
    "   AND i.expires_at > :now"
)
_DELETE_EXPIRED = text(
    "DELETE FROM app.invitation WHERE organization_id = :org AND status = 'pending'"
    "   AND expires_at < :now AND expires_at < statement_timestamp()"
)


# Any: rows of a `text()` query are untyped.
def _record(row: Row[Any]) -> InvitationRecord:
    return InvitationRecord(
        id=row.id,
        organization_id=row.organization_id,
        email=row.email,
        roles=tuple(row.roles),
        expires_at=row.expires_at,
        invited_by=row.invited_by,
    )


async def is_active_member(
    session: AsyncSession, organization_id: UUID, *, subject: str | None, email: str
) -> bool:
    params = {"org": organization_id, "subject": subject, "email": email}
    return bool((await session.execute(_ACTIVE_MEMBER, params)).scalar_one())


async def upsert_pending(
    session: AsyncSession,
    *,
    invitation_id: UUID,
    organization_id: UUID,
    email: str,
    subject: str,
    roles: tuple[str, ...],
    invited_by: UUID | None,
    now: datetime,
    expires_at: datetime,
) -> InvitationRecord:
    params = {
        "id": invitation_id,
        "org": organization_id,
        "email": email,
        "subject": subject,
        "roles": list(roles),
        "invited_by": invited_by,
        "now": now,
        "expires": expires_at,
    }
    return _record((await session.execute(_UPSERT_PENDING, params)).one())


async def own_pending(
    session: AsyncSession, user_id: UUID, now: datetime, invitation_id: UUID | None = None
) -> list[OwnInvitation]:
    """The user's pending invitations (personal scope), oldest first; one if `invitation_id`."""
    params = {"user": user_id, "now": now, "id": invitation_id}
    rows = (await session.execute(_OWN_PENDING, params)).all()
    return [
        OwnInvitation(
            id=row.id,
            organization_id=row.organization_id,
            slug=row.slug,
            name=row.name,
            is_main=row.is_main,
            roles=tuple(row.roles),
            expires_at=row.expires_at,
        )
        for row in rows
    ]


async def lock_pending(
    session: AsyncSession, invitation_id: UUID, organization_id: UUID, subject: str, now: datetime
) -> InvitationRecord | None:
    params = {"id": invitation_id, "org": organization_id, "subject": subject, "now": now}
    row = (await session.execute(_LOCK_PENDING, params)).one_or_none()
    return None if row is None else _record(row)


async def mark_accepted(
    session: AsyncSession, invitation_id: UUID, organization_id: UUID, user_id: UUID, at: datetime
) -> None:
    params = {"id": invitation_id, "org": organization_id, "user": user_id, "at": at}
    await session.execute(_MARK_ACCEPTED, params)


@dataclass(frozen=True, slots=True)
class InvitationEmail:
    email: str
    subject: str
    expires_at: datetime
    organization_name: str


async def for_email(
    session: AsyncSession, invitation_id: UUID, organization_id: UUID, now: datetime
) -> InvitationEmail | None:
    """The pending, unexpired invitation to write about; None otherwise."""
    params = {"id": invitation_id, "org": organization_id, "now": now}
    row = (await session.execute(_FOR_EMAIL, params)).one_or_none()
    if row is None:
        return None
    return InvitationEmail(
        email=row.email, subject=row.subject, expires_at=row.expires_at, organization_name=row.name
    )


async def delete_expired(session: AsyncSession, organization_id: UUID, now: datetime) -> int:
    """Delete the organisation's expired pending invitations; returns how many."""
    result = await session.execute(_DELETE_EXPIRED, {"org": organization_id, "now": now})
    assert isinstance(result, CursorResult)  # a DELETE
    return result.rowcount
