"""Users, the main organization and visitor memberships (DATABASE_DESIGN.md §6)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.identity.domain.profile import NewUserProfile

VISITOR: Final = "visitor"


@dataclass(frozen=True, slots=True)
class ProfileRecord:
    id: UUID
    display_name: str
    email: str
    orcid: str | None
    locale: str


@dataclass(frozen=True, slots=True)
class ProfileUpdate:
    """Fields of `PATCH /me`; a field left as `None` in `display_name` or `locale` is kept, and
    `orcid` is written only when `set_orcid` (it may be cleared)."""

    display_name: str | None = None
    locale: str | None = None
    orcid: str | None = None
    set_orcid: bool = False


@dataclass(frozen=True, slots=True)
class Contact:
    """Where and in which language to write to a user (e-mails, E2.6b)."""

    email: str
    locale: str
    disabled_at: datetime | None


@dataclass(frozen=True, slots=True)
class UserRecord:
    id: UUID
    display_name: str
    locale: str
    disabled_at: datetime | None


_FIND_BY_SUBJECT = text(
    "SELECT id, display_name, locale, disabled_at FROM app.app_user WHERE keycloak_sub = :sub"
)
_CONTACT = text("SELECT email, locale, disabled_at FROM app.app_user WHERE id = :id")
_PROFILE = text("SELECT id, display_name, email, orcid, locale FROM app.app_user WHERE id = :id")
_UPDATE_PROFILE = text(
    "UPDATE app.app_user SET"
    " display_name = COALESCE(CAST(:display_name AS text), display_name),"
    " locale = COALESCE(CAST(:locale AS text), locale),"
    " orcid = CASE WHEN :set_orcid THEN CAST(:orcid AS text) ELSE orcid END"
    " WHERE id = :id"
)
_MAIN_ORGANIZATION = text("SELECT id FROM app.organization WHERE is_main")
# ON CONFLICT: a concurrent first call of the same subject waits for the other transaction and
# inserts nothing; the caller then reads the winner's row.
_INSERT_USER = text(
    "INSERT INTO app.app_user (id, keycloak_sub, display_name, email, locale)"
    " VALUES (:id, :sub, :display_name, :email, :locale)"
    " ON CONFLICT (keycloak_sub) DO NOTHING RETURNING id"
)
_INSERT_MEMBERSHIP = text(
    "INSERT INTO app.membership (id, organization_id, user_id) VALUES (:id, :org, :user)"
)
_INSERT_MEMBERSHIP_ROLE = text(
    "INSERT INTO app.membership_role (membership_id, organization_id, role_code)"
    " VALUES (:membership, :org, :role)"
)


async def find_by_subject(session: AsyncSession, subject: str) -> UserRecord | None:
    row = (await session.execute(_FIND_BY_SUBJECT, {"sub": subject})).one_or_none()
    if row is None:
        return None
    return UserRecord(
        id=row.id, display_name=row.display_name, locale=row.locale, disabled_at=row.disabled_at
    )


async def main_organization_id(session: AsyncSession) -> UUID | None:
    value = (await session.execute(_MAIN_ORGANIZATION)).scalar_one_or_none()
    return value if isinstance(value, UUID) else None


async def insert_user(session: AsyncSession, user_id: UUID, profile: NewUserProfile) -> bool:
    """True when this call created the user, False when the subject already existed."""
    created = await session.execute(
        _INSERT_USER,
        {
            "id": user_id,
            "sub": profile.keycloak_sub,
            "display_name": profile.display_name,
            "email": profile.email,
            "locale": profile.locale,
        },
    )
    return created.scalar_one_or_none() is not None


async def add_visitor_membership(
    session: AsyncSession, membership_id: UUID, organization_id: UUID, user_id: UUID
) -> None:
    params = {"id": membership_id, "org": organization_id, "user": user_id}
    await session.execute(_INSERT_MEMBERSHIP, params)
    await session.execute(
        _INSERT_MEMBERSHIP_ROLE,
        {"membership": membership_id, "org": organization_id, "role": VISITOR},
    )


async def profile(session: AsyncSession, user_id: UUID) -> ProfileRecord | None:
    row = (await session.execute(_PROFILE, {"id": user_id})).one_or_none()
    if row is None:
        return None
    return ProfileRecord(
        id=row.id,
        display_name=row.display_name,
        email=row.email,
        orcid=row.orcid,
        locale=row.locale,
    )


async def update_profile(session: AsyncSession, user_id: UUID, update: ProfileUpdate) -> None:
    await session.execute(
        _UPDATE_PROFILE,
        {
            "id": user_id,
            "display_name": update.display_name,
            "locale": update.locale,
            "orcid": update.orcid,
            "set_orcid": update.set_orcid,
        },
    )


_SUBJECT = text("SELECT keycloak_sub FROM app.app_user WHERE id = :id")


async def subject(session: AsyncSession, user_id: UUID) -> str:
    """Identity-provider subject of an existing user (`app_user.keycloak_sub`)."""
    value = (await session.execute(_SUBJECT, {"id": user_id})).scalar_one()
    return str(value)


async def contact(session: AsyncSession, user_id: UUID) -> Contact | None:
    row = (await session.execute(_CONTACT, {"id": user_id})).one_or_none()
    if row is None:
        return None
    return Contact(email=row.email, locale=row.locale, disabled_at=row.disabled_at)
