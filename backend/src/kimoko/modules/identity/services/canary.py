"""The canary organisation and its author, the identity side of `kimoko bootstrap-canary`
(E11.8, SEC-19, ADR 0082). Idempotent: run again, it changes nothing.

1. An organisation that is **not** the main one, hosted in the country of the main organisation.
   No main organisation yet is a refusal: `kimoko bootstrap` comes first.
2. Its author, an `app_user` without identity account: the subject `canary:<slug>` matches no
   Keycloak account, so nobody can sign in as that person. Like any account, a visitor of the
   main organisation (✅), as just-in-time provisioning would make it.
3. Its membership of the canary organisation with `author`.

Journal (INV-6): `ORGANIZATION_CREATED` in the canary organisation's chain, `USER_PROVISIONED` in
the main organisation's chain (as just-in-time provisioning), `ROLE_GRANTED` in the canary chain;
each only when this call writes it, by the system actor `system:canary`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import i18n, ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.identity.domain.profile import new_user_profile
from kimoko.modules.identity.repositories import memberships, organizations, users

CANARY_ACTOR: Final = AuditActor.system_actor("system:canary")
CANARY_ROLE: Final = "author"
CANARY_DISPLAY_NAME: Final = "Auteur canari"


class MainOrganizationMissingError(Exception):
    """No main organisation: run `kimoko bootstrap` first."""


@dataclass(frozen=True, slots=True)
class CanaryMember:
    organization_id: UUID
    user_id: UUID
    organization_created: bool
    user_created: bool
    role_granted: bool


def canary_subject(slug: str) -> str:
    return f"canary:{slug}"


class CanaryMemberService:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], audit: AuditLog | None = None
    ) -> None:
        self._sessions = sessions
        self._audit = audit or AuditLog()

    async def ensure(self, *, slug: str, name: str) -> CanaryMember:
        main_id, country = await self._main_organization()
        organization_id, organization_created = await self._organization(slug, name, country)
        user_id, user_created = await self._user(slug, main_id)
        async with UnitOfWork(self._sessions, DbScope.for_organization(organization_id)) as uow:
            membership_id = await memberships.ensure_membership(
                uow.session, ids.new_id(), organization_id, user_id
            )
            granted = await memberships.grant_role(
                uow.session, membership_id, organization_id, CANARY_ROLE, granted_by=None
            )
            if granted:
                await self._audit.append(
                    uow, CANARY_ACTOR, AuditOperation.ROLE_GRANTED, "membership", membership_id,
                    {"user_id": str(user_id), "role": CANARY_ROLE},
                )  # fmt: skip
        return CanaryMember(organization_id, user_id, organization_created, user_created, granted)

    async def _main_organization(self) -> tuple[UUID, str]:
        # The organisation table is global (no RLS): any scope reads it.
        async with UnitOfWork(self._sessions, DbScope.for_organization(ids.new_id())) as uow:
            main = await organizations.main_organization(uow.session)
            detail = None if main is None else await organizations.detail(uow.session, main.id)
        if detail is None:
            raise MainOrganizationMissingError
        return detail.id, detail.hosting_country

    async def _organization(self, slug: str, name: str, country: str) -> tuple[UUID, bool]:
        new_id = ids.new_id()
        async with UnitOfWork(self._sessions, DbScope.for_organization(new_id)) as uow:
            created = await organizations.insert_organization(
                uow.session, new_id, slug=slug, name=name, country=country
            )
            if created:
                await self._audit.append(
                    uow, CANARY_ACTOR, AuditOperation.ORGANIZATION_CREATED, "organization",
                    new_id, {"slug": slug, "is_main": False},
                )  # fmt: skip
                return new_id, True
        async with UnitOfWork(self._sessions, DbScope.for_organization(new_id)) as uow:
            existing = await organizations.by_slug(uow.session, slug)
        if existing is None:  # pragma: no cover - the slug was taken by the conflict
            raise RuntimeError("canary organisation missing")
        return existing.id, False

    async def _user(self, slug: str, main_id: UUID) -> tuple[UUID, bool]:
        subject = canary_subject(slug)
        profile = new_user_profile(
            subject=subject,
            email=f"canary@{slug}.invalid",  # RFC 2606: never delivered
            display_name=CANARY_DISPLAY_NAME,
            locale=None,
            supported_locales=i18n.SUPPORTED_LOCALES,
            default_locale=i18n.DEFAULT_LOCALE,
        )
        user_id = ids.new_id()
        async with UnitOfWork(self._sessions, DbScope.for_organization(main_id)) as uow:
            created = await users.insert_user(uow.session, user_id, profile)
            if created:
                membership_id = ids.new_id()
                await users.add_visitor_membership(uow.session, membership_id, main_id, user_id)
                await self._audit.append(
                    uow, CANARY_ACTOR, AuditOperation.USER_PROVISIONED, "app_user", user_id,
                    {"membership_id": str(membership_id), "roles": ["visitor"]},
                )  # fmt: skip
                return user_id, True
            user = await users.find_by_subject(uow.session, subject)
        if user is None:  # pragma: no cover - the row exists after the INSERT or its conflict
            raise RuntimeError("canary user missing")
        return user.id, False
