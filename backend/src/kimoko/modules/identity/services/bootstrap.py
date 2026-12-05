"""`kimoko bootstrap`: the main organisation and its first administrator (DATABASE_DESIGN.md
§18.2, DEPLOYMENT.md §10 step 10). Idempotent: run again, it changes nothing.

1. The main organisation (`is_main`), created with `slug`, `name` and `hosting_country` if absent.
   Another main organisation with a different slug is a refusal: there is only one (✅).
2. The administrator's identity account, found by e-mail or created without role; a new account
   receives the setup e-mail. An e-mail failure does not stop the bootstrap (no mail relay yet in
   development): the result says it was not sent.
3. The `app_user` (the same row that just-in-time provisioning would create), its membership of
   the main organisation with `visitor` (✅ every account is a visitor of the main organisation)
   and `org_admin`, and the platform role `platform_operator`.
4. Both roles are sensitive: the account enters the `mfa-required` group (H-27, SEC-01).

Keycloak is called before the transactions, so a Keycloak failure writes nothing (503).
Journal (INV-6): `USER_PROVISIONED` and the organisation roles in the main organisation's chain,
the platform role in the `platform` chain, each in the transaction that writes it, by the system
actor `system:bootstrap`. Two transactions, since one cannot hold both scopes (DB-04).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import i18n, ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import KimokoError
from kimoko.modules.identity.domain.profile import new_user_profile
from kimoko.modules.identity.repositories import memberships, organizations, users
from kimoko.modules.identity.services.identity_provider import IdentityProvider

_log = structlog.get_logger("kimoko.identity.bootstrap")

ORGANIZATION_ROLES: Final = ("visitor", "org_admin")
PLATFORM_ROLES: Final = ("platform_operator",)
BOOTSTRAP_ACTOR: Final = AuditActor.system_actor("system:bootstrap")


class MainOrganizationConflictError(Exception):
    """A main organisation already exists with another slug."""


@dataclass(frozen=True, slots=True)
class BootstrapRequest:
    slug: str
    name: str
    hosting_country: str
    admin_email: str


@dataclass(frozen=True, slots=True)
class BootstrapResult:
    organization_id: UUID
    user_id: UUID
    organization_created: bool
    account_created: bool
    setup_email_sent: bool
    roles_granted: tuple[str, ...]


class BootstrapService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        provider: IdentityProvider,
        audit: AuditLog | None = None,
    ) -> None:
        self._sessions = sessions
        self._provider = provider
        self._audit = audit or AuditLog()

    async def run(self, request: BootstrapRequest) -> BootstrapResult:
        organization_id, organization_created = await self._main_organization(request)

        account = await self._provider.find_account(request.admin_email)
        account_created = account is None
        if account is None:
            account = await self._provider.create_account(request.admin_email)
        setup_email_sent = False
        if account_created:
            try:
                await self._provider.send_setup_email(account.subject)
                setup_email_sent = True
            except KimokoError:
                _log.warning("setup_email_not_sent", subject=account.subject)
        await self._provider.require_second_factor(account.subject, required=True)

        async with UnitOfWork(self._sessions, DbScope.for_organization(organization_id)) as uow:
            user = await users.find_by_subject(uow.session, account.subject)
            if user is None:
                profile = new_user_profile(
                    subject=account.subject,
                    email=account.email,
                    display_name=None,
                    locale=None,
                    supported_locales=i18n.SUPPORTED_LOCALES,
                    default_locale=i18n.DEFAULT_LOCALE,
                )
                provisioned = await users.insert_user(uow.session, ids.new_id(), profile)
                user = await users.find_by_subject(uow.session, account.subject)
            else:
                provisioned = False
            if user is None:  # pragma: no cover - the row exists after the INSERT or its conflict
                raise RuntimeError("bootstrap user missing")
            membership_id = await memberships.ensure_membership(
                uow.session, ids.new_id(), organization_id, user.id
            )
            if provisioned:
                await self._audit.append(
                    uow, BOOTSTRAP_ACTOR, AuditOperation.USER_PROVISIONED, "app_user", user.id,
                    {"membership_id": str(membership_id), "roles": []},
                )  # fmt: skip
            granted = []
            for role in ORGANIZATION_ROLES:
                if await memberships.grant_role(
                    uow.session, membership_id, organization_id, role, granted_by=None
                ):
                    granted.append(role)
                    await self._audit.append(
                        uow, BOOTSTRAP_ACTOR, AuditOperation.ROLE_GRANTED, "membership",
                        membership_id, {"user_id": str(user.id), "role": role},
                    )  # fmt: skip

        # Platform roles belong to the `platform` chain, which only a platform transaction can
        # write (DB-04): a second transaction. Run again, the command completes what is missing.
        async with UnitOfWork(self._sessions, DbScope.for_platform()) as uow:
            for role in PLATFORM_ROLES:
                if await memberships.grant_platform_role(
                    uow.session, user.id, role, granted_by=None
                ):
                    granted.append(role)
                    await self._audit.append(
                        uow, BOOTSTRAP_ACTOR, AuditOperation.ROLE_GRANTED, "app_user", user.id,
                        {"role": role},
                    )  # fmt: skip

        result = BootstrapResult(
            organization_id=organization_id,
            user_id=user.id,
            organization_created=organization_created,
            account_created=account_created,
            setup_email_sent=setup_email_sent,
            roles_granted=tuple(granted),
        )
        _log.info(
            "bootstrap_done",
            organization_id=str(organization_id),
            user_id=str(user.id),
            organization_created=organization_created,
            account_created=account_created,
            setup_email_sent=setup_email_sent,
            roles_granted=list(granted),
        )
        return result

    async def _main_organization(self, request: BootstrapRequest) -> tuple[UUID, bool]:
        new_id = ids.new_id()
        # The organisation table is global (no RLS): its own transaction, scoped to the new id.
        async with UnitOfWork(self._sessions, DbScope.for_organization(new_id)) as uow:
            existing = await organizations.main_organization(uow.session)
            if existing is None:
                await organizations.insert_main_organization(
                    uow.session,
                    new_id,
                    slug=request.slug,
                    name=request.name,
                    country=request.hosting_country,
                )
                existing = await organizations.main_organization(uow.session)
        if existing is None or existing.slug != request.slug:
            raise MainOrganizationConflictError
        return existing.id, existing.id == new_id
