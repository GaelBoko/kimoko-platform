"""The member's own profile: `GET /me` and `PATCH /me` (API_SPECIFICATION.md §8.1).

Everything is read in the personal scope of the member (H-25, ADR 0013): their profile, their
active memberships with their roles (RLS `own_membership`), their platform roles, and the
invitations waiting for their answer (RLS `own_invitation`, H-28). Nothing of an
organisation the member does not belong to can appear (INV-5).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.identity.domain.default_organization import (
    MembershipSummary,
    default_organization,
)
from kimoko.modules.identity.repositories import invitations, memberships, users
from kimoko.modules.identity.repositories.invitations import OwnInvitation
from kimoko.modules.identity.repositories.memberships import OwnMembership
from kimoko.modules.identity.repositories.users import ProfileRecord, ProfileUpdate
from kimoko.modules.identity.services.authentication import AuthenticatedUser

_log = structlog.get_logger("kimoko.identity")


@dataclass(frozen=True, slots=True)
class MemberProfile:
    profile: ProfileRecord
    memberships: tuple[OwnMembership, ...]
    default_organization_id: UUID | None
    platform_roles: tuple[str, ...]
    pending_invitations: tuple[OwnInvitation, ...]


class ProfileService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def me(self, user: AuthenticatedUser) -> MemberProfile:
        async with UnitOfWork(self._sessions, DbScope.for_user(user.id)) as uow:
            return await self._read(uow.session, user.id)

    async def update(self, user: AuthenticatedUser, update: ProfileUpdate) -> MemberProfile:
        async with UnitOfWork(self._sessions, DbScope.for_user(user.id)) as uow:
            await users.update_profile(uow.session, user.id, update)
            # TODO(E2): AuditLog.append(USER_PROFILE_UPDATED) in this transaction (INV-6);
            # `audit_log` does not exist before E2. Field names only, never their values.
            result = await self._read(uow.session, user.id)
        _log.info("user_profile_updated", user_id=str(user.id))
        return result

    @staticmethod
    async def _read(session: AsyncSession, user_id: UUID) -> MemberProfile:
        profile = await users.profile(session, user_id)
        if profile is None:  # pragma: no cover - authenticated users exist
            raise KimokoError(ErrorCode.UNAUTHENTICATED)
        own = tuple(await memberships.own_memberships(session, user_id))
        summaries = (
            MembershipSummary(m.organization_id, m.is_main, m.joined_at, frozenset(m.roles))
            for m in own
        )
        return MemberProfile(
            profile=profile,
            memberships=own,
            default_organization_id=default_organization(summaries),
            platform_roles=await memberships.platform_roles(session, user_id),
            # Policy `own_invitation`: invitations addressed to this account only (H-28).
            pending_invitations=tuple(await invitations.own_pending(session, user_id, clock.now())),
        )
