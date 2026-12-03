"""Authentication of a request: from a verified token to a Kimoko member (SECURITY_MODEL.md §4).

1. Lookup by `keycloak_sub` in the personal scope without user (H-25, ADR 0013): global tables
   only, nothing can be written.
2. Unknown subject: just-in-time provisioning (§4.4) in **one** transaction whose
   `app.current_org_id` is the main organization (DATABASE_DESIGN.md §6): `app_user`, then the
   membership with the role `visitor` ✅. Idempotent under concurrency: the loser of a race on
   `keycloak_sub` creates nothing and reads the winner's user.
3. Disabled account (`disabled_at`) → `401 UNAUTHENTICATED`, like any other refusal.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import i18n, ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.tokens import VerifiedToken
from kimoko.modules.identity.domain.profile import new_user_profile
from kimoko.modules.identity.repositories import users
from kimoko.modules.identity.repositories.users import UserRecord

_log = structlog.get_logger("kimoko.identity")


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    """The member behind a request. Roles are loaded per organization later (E1.3), never from
    the token."""

    id: UUID
    subject: str
    display_name: str
    locale: str
    mfa: bool


class AuthenticationService:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], audit: AuditLog | None = None
    ) -> None:
        self._sessions = sessions
        self._audit = audit or AuditLog()

    async def authenticate(self, token: VerifiedToken) -> AuthenticatedUser:
        async with UnitOfWork(self._sessions, DbScope.for_user(None)) as uow:
            user = await users.find_by_subject(uow.session, token.subject)
            main_org = None if user else await users.main_organization_id(uow.session)
        if user is None:
            user = await self._provision(token, main_org)
        if user.disabled_at is not None:
            _log.info("authentication_refused", reason="disabled", user_id=str(user.id))
            raise KimokoError(ErrorCode.UNAUTHENTICATED)
        return AuthenticatedUser(
            id=user.id,
            subject=token.subject,
            display_name=user.display_name,
            locale=user.locale,
            mfa=token.mfa,
        )

    async def _provision(self, token: VerifiedToken, main_org: UUID | None) -> UserRecord:
        profile = new_user_profile(
            subject=token.subject,
            email=token.email,
            display_name=token.display_name,
            locale=token.locale,
            supported_locales=i18n.SUPPORTED_LOCALES,
            default_locale=i18n.DEFAULT_LOCALE,
        )
        if main_org is None:
            # Installation not bootstrapped (`kimoko bootstrap`, E1.5): nobody can be attached.
            _log.error("main_organization_missing")
            raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
        user_id = ids.new_id()
        async with UnitOfWork(self._sessions, DbScope.for_organization(main_org)) as uow:
            created = await users.insert_user(uow.session, user_id, profile)
            if created:
                membership_id = ids.new_id()
                await users.add_visitor_membership(uow.session, membership_id, main_org, user_id)
                # INV-6: same transaction, chain of the main organisation; the new member acts
                # on their own account, outside any role (actor_role NULL).
                await self._audit.append(
                    uow,
                    AuditActor.user(user_id),
                    AuditOperation.USER_PROVISIONED,
                    "app_user",
                    user_id,
                    {"membership_id": str(membership_id), "roles": ["visitor"]},
                )
            user = await users.find_by_subject(uow.session, token.subject)
        if user is None:  # pragma: no cover - the row exists after the INSERT or its conflict
            raise KimokoError(ErrorCode.INTERNAL_ERROR)
        if created:
            _log.info("user_provisioned", user_id=str(user.id), organization_id=str(main_org))
        return user
