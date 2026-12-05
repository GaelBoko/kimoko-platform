"""Invitations (API_SPECIFICATION.md §8.1, SECURITY_MODEL.md §4.4; H-28, ADR 0016).

- `invite` (`POST /organizations/{org_id}/invitations`): same checks as the member list
  (active organisation, `org.members.manage` with second factor). The roles follow the rules of
  `PUT .../roles`. An active member, matched by account or address, gives
  `409 MEMBER_ALREADY_EXISTS`. The identity account is found or created *before* anything is
  written (a provider failure is `503` with nothing written); a sensitive role puts it in the
  group `mfa-required` at once, so that the first sign-in already asks for the second factor
  (DEP-14, H-30). The setup e-mail goes, after the commit, only to an account that has not
  finished its setup: an active account is never asked to reset its password. If that e-mail
  fails, the invitation exists and inviting again sends it again. An active account is told
  instead by the event `ActiveAccountInvited`, written with the invitation, whose handler
  (`worker-default`) sends a short e-mail through the relay (E2.6c, DEP-06).
- `accept` (`POST /me/invitations/{id}:accept`): the invitation is read in the personal scope
  of the caller (policy `own_invitation`, H-25), then accepted in its organisation: membership
  created or reactivated, roles granted, invitation `accepted`. Unknown, expired, already
  accepted or someone else's: `404`.

Operations `USER_INVITED`, `INVITATION_ACCEPTED`: journalled in the same transaction (INV-6),
on the invitation, with identifiers and role codes (never the address, SEC-06).

`on_commit` (E2.5b) runs in the transaction of the action: the router stores there the response
of an `Idempotency-Key` request (`core.idempotency.IdempotentResponse`), so a replay answers the
first response without inviting (or sending the setup e-mail) again.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, i18n, ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError, NotFoundError
from kimoko.core.events import Outbox
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.identity.domain.invitations import expires_at, normalize_email
from kimoko.modules.identity.domain.members import CURRENT_PHASE, invalid_roles
from kimoko.modules.identity.domain.second_factor import requires_second_factor
from kimoko.modules.identity.events import ActiveAccountInvited
from kimoko.modules.identity.repositories import invitations, memberships, organizations
from kimoko.modules.identity.repositories.invitations import InvitationRecord
from kimoko.modules.identity.repositories.memberships import OwnMembership
from kimoko.modules.identity.services.authentication import AuthenticatedUser
from kimoko.modules.identity.services.identity_provider import IdentityProvider
from kimoko.modules.identity.services.members import (
    invalid_roles_error,
    require_member_management,
)

_log = structlog.get_logger("kimoko.identity")


@dataclass(frozen=True, slots=True)
class InvitationRequest:
    email: str
    roles: frozenset[str]


class InvitationService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        audit: AuditLog | None = None,
        outbox: Outbox | None = None,
    ) -> None:
        self._sessions = sessions
        self._audit = audit or AuditLog()
        self._outbox = outbox or Outbox()

    async def invite(
        self,
        policy: AccessPolicy,
        provider: IdentityProvider,
        organization_id: UUID,
        request: InvitationRequest,
        *,
        on_commit: CommitHook[InvitationRecord] | None = None,
    ) -> InvitationRecord:
        require_member_management(policy, organization_id)
        email = normalize_email(request.email)
        if email is None:
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR,
                field_errors=[FieldError("email", "INVALID", i18n.translate("validation.INVALID"))],
            )
        roles = tuple(sorted(request.roles))
        context = policy.context
        async with UnitOfWork(self._sessions, context.db_scope()) as uow:
            session = uow.session
            organization = await organizations.detail(session, organization_id)
            if organization is None:  # pragma: no cover - the active organisation exists
                raise NotFoundError()
            assignable = await memberships.assignable_roles(session, CURRENT_PHASE)
            if invalid_roles(roles, assignable, main_organization=organization.is_main):
                raise invalid_roles_error()
            if await invitations.is_active_member(
                session, organization_id, subject=None, email=email
            ):
                raise KimokoError(ErrorCode.MEMBER_ALREADY_EXISTS)
            account = await provider.find_account(email) or await provider.create_account(email)
            if await invitations.is_active_member(
                session, organization_id, subject=account.subject, email=email
            ):
                raise KimokoError(ErrorCode.MEMBER_ALREADY_EXISTS)
            if requires_second_factor(roles):
                await provider.require_second_factor(account.subject, required=True)
            now = clock.now()
            record = await invitations.upsert_pending(
                session,
                invitation_id=ids.new_id(),
                organization_id=organization_id,
                email=email,
                subject=account.subject,
                roles=roles,
                invited_by=context.user_id,
                now=now,
                expires_at=expires_at(now, organization.settings),
            )
            await self._audit.append(
                uow,
                AuditActor.of(context),
                AuditOperation.USER_INVITED,
                "invitation",
                record.id,
                {"roles": list(roles)},
            )
            if not account.needs_setup:
                await self._outbox.add(
                    uow, AuditActor.of(context), ActiveAccountInvited(invitation_id=record.id)
                )
            if on_commit is not None:
                await on_commit(uow, record)
        _log.info(
            "user_invited",
            organization_id=str(organization_id),
            invitation_id=str(record.id),
        )
        if account.needs_setup:
            await provider.send_setup_email(account.subject)
        return record

    async def accept(
        self,
        user: AuthenticatedUser,
        provider: IdentityProvider,
        invitation_id: UUID,
        *,
        on_commit: CommitHook[OwnMembership] | None = None,
    ) -> OwnMembership:
        now = clock.now()
        async with UnitOfWork(self._sessions, DbScope.for_user(user.id)) as uow:
            found = await invitations.own_pending(uow.session, user.id, now, invitation_id)
        if not found:
            raise NotFoundError()
        own = found[0]
        organization_id = own.organization_id
        # The caller is not a member yet: the transaction is opened in the organisation of an
        # invitation that the RLS has just shown to be theirs, and locked again below.
        scope = DbScope.for_organization(organization_id, user.id)
        async with UnitOfWork(self._sessions, scope) as uow:
            session = uow.session
            record = await invitations.lock_pending(
                session, invitation_id, organization_id, user.subject, now
            )
            if record is None:
                raise NotFoundError()
            membership_id = await memberships.ensure_membership(
                session, ids.new_id(), organization_id, user.id
            )
            for role in record.roles:
                await memberships.grant_role(
                    session, membership_id, organization_id, role, granted_by=record.invited_by
                )
            if requires_second_factor(record.roles):
                await provider.require_second_factor(user.subject, required=True)
            await invitations.mark_accepted(session, invitation_id, organization_id, user.id, now)
            # The new member holds no role of this organisation until the commit: actor_role NULL.
            await self._audit.append(
                uow,
                AuditActor.user(user.id),
                AuditOperation.INVITATION_ACCEPTED,
                "invitation",
                invitation_id,
                {"membership_id": str(membership_id), "roles": sorted(record.roles)},
            )
            member = await memberships.member(session, organization_id, user.id)
            accepted = OwnMembership(
                organization_id=organization_id,
                slug=own.slug,
                name=own.name,
                is_main=own.is_main,
                joined_at=member.joined_at,
                roles=member.roles,
            )
            if on_commit is not None:
                await on_commit(uow, accepted)
        _log.info(
            "invitation_accepted",
            organization_id=str(organization_id),
            invitation_id=str(invitation_id),
        )
        return accepted
