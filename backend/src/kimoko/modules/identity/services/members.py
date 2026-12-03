"""Members of the active organisation (API_SPECIFICATION.md §8.1, E1.5d).

`org.members.manage` (`org_admin`, with its second factor, SEC-01) is required before anything
is read or changed; the organisation of the path must be the active one, otherwise `404`
(INV-5, API-02). Everything runs under the RLS of the organisation.

- `list`: active members, paginated by signed cursor (§6).
- `set_roles` / `remove`: under a lock per organisation, so that it always keeps an
  administrator (`409 LAST_ORG_ADMIN`, API-05). Granting a sensitive role puts the account in
  the Keycloak group `mfa-required` *before* the commit (DEP-14): if Keycloak fails, nothing is
  written. H-30 (ADR 0018): the group is never left automatically in phase 1, since the roles
  the member holds in other organisations are out of sight here (RLS); a stricter account is
  the safe side.

Operations `ROLE_GRANTED`, `ROLE_REVOKED` (one entry per role) and `MEMBERSHIP_REVOKED` are
journalled in the same transaction (INV-6), on the membership, with identifiers and role codes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, i18n
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError, NotFoundError
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.identity.domain.members import (
    CURRENT_PHASE,
    ORG_ADMIN,
    invalid_roles,
    leaves_no_admin,
    role_change,
)
from kimoko.modules.identity.domain.second_factor import requires_second_factor
from kimoko.modules.identity.repositories import memberships, organizations, users
from kimoko.modules.identity.repositories.memberships import MemberRecord
from kimoko.modules.identity.services.identity_provider import IdentityProvider

_ENDPOINT: Final = "GET /organizations/{org_id}/members"


def require_member_management(policy: AccessPolicy, organization_id: UUID) -> None:
    """The organisation of the path is the active one (else `404`, INV-5), and the caller holds
    `org.members.manage` with its second factor (SEC-01)."""
    if policy.context.organization_id != organization_id:
        raise NotFoundError()
    policy.require(Permission.ORG_MEMBERS_MANAGE)


def invalid_roles_error() -> KimokoError:
    return KimokoError(
        ErrorCode.VALIDATION_ERROR,
        field_errors=[FieldError("roles", "INVALID", i18n.translate("validation.INVALID"))],
    )


@dataclass(frozen=True, slots=True)
class MemberPage:
    items: list[MemberRecord]
    next_cursor: str | None


class MemberService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        cursors: CursorCodec,
        audit: AuditLog | None = None,
    ) -> None:
        self._sessions = sessions
        self._cursors = cursors
        self._audit = audit or AuditLog()

    def _require(self, policy: AccessPolicy, organization_id: UUID) -> None:
        require_member_management(policy, organization_id)

    async def set_roles(
        self,
        policy: AccessPolicy,
        provider: IdentityProvider,
        organization_id: UUID,
        user_id: UUID,
        roles: frozenset[str],
    ) -> MemberRecord:
        """Replace the roles of an active member (PUT .../members/{user_id}/roles)."""
        self._require(policy, organization_id)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            session = uow.session
            await memberships.lock_members(session, organization_id)
            organization = await organizations.detail(session, organization_id)
            assignable = await memberships.assignable_roles(session, CURRENT_PHASE)
            main = organization is not None and organization.is_main
            refused = invalid_roles(sorted(roles), assignable, main_organization=main)
            if refused:
                raise invalid_roles_error()
            target = await memberships.active_membership(session, organization_id, user_id)
            if target is None:
                raise NotFoundError()
            admins = await memberships.administrators(session, organization_id)
            if leaves_no_admin(admins, user_id, target_keeps_admin=ORG_ADMIN in roles):
                raise KimokoError(ErrorCode.LAST_ORG_ADMIN)
            change = role_change(target.roles, roles)
            actor = AuditActor.of(policy.context)
            if change.revoked:
                await memberships.revoke_roles(session, target.id, organization_id, change.revoked)
            for role in sorted(change.revoked):
                await self._audit.append(
                    uow, actor, AuditOperation.ROLE_REVOKED, "membership", target.id,
                    {"user_id": str(user_id), "role": role},
                )  # fmt: skip
            for role in sorted(change.granted):
                await memberships.grant_role(
                    session, target.id, organization_id, role, granted_by=policy.context.user_id
                )
                await self._audit.append(
                    uow, actor, AuditOperation.ROLE_GRANTED, "membership", target.id,
                    {"user_id": str(user_id), "role": role},
                )  # fmt: skip
            if requires_second_factor(change.granted):
                subject = await users.subject(session, user_id)
                await provider.require_second_factor(subject, required=True)
            return await memberships.member(session, organization_id, user_id)

    async def remove(self, policy: AccessPolicy, organization_id: UUID, user_id: UUID) -> None:
        """Revoke an active membership (DELETE .../members/{user_id})."""
        self._require(policy, organization_id)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            session = uow.session
            await memberships.lock_members(session, organization_id)
            target = await memberships.active_membership(session, organization_id, user_id)
            if target is None:
                raise NotFoundError()
            admins = await memberships.administrators(session, organization_id)
            if leaves_no_admin(admins, user_id, target_keeps_admin=False):
                raise KimokoError(ErrorCode.LAST_ORG_ADMIN)
            await memberships.revoke_membership(session, target.id, organization_id, clock.now())
            await self._audit.append(
                uow,
                AuditActor.of(policy.context),
                AuditOperation.MEMBERSHIP_REVOKED,
                "membership",
                target.id,
                {"user_id": str(user_id), "roles": sorted(target.roles)},
            )

    async def list(
        self, policy: AccessPolicy, organization_id: UUID, *, limit: int, cursor: str | None
    ) -> MemberPage:
        self._require(policy, organization_id)
        context = policy.context
        # The cursor is bound to this organisation: replayed elsewhere it is invalid.
        scope = query_scope(_ENDPOINT, org=str(organization_id))
        after = None if cursor is None else _position(self._cursors.decode(cursor, scope=scope))
        async with UnitOfWork(self._sessions, context.db_scope()) as uow:
            rows = await memberships.members(
                uow.session, organization_id, after=after, limit=limit + 1
            )
        items, more = rows[:limit], len(rows) > limit
        next_cursor = None
        if more:
            last = items[-1]
            position = CursorPosition(scope, (last.joined_at.isoformat(), str(last.user_id)))
            next_cursor = self._cursors.encode(position)
        return MemberPage(items=items, next_cursor=next_cursor)


def _position(position: CursorPosition) -> tuple[datetime, UUID]:
    try:
        joined_at, user_id = position.after
        if not isinstance(joined_at, str) or not isinstance(user_id, str):
            raise ValueError
        return datetime.fromisoformat(joined_at), UUID(user_id)
    except ValueError:
        raise KimokoError(ErrorCode.INVALID_CURSOR) from None
