"""Reading an organisation: `GET /organizations/{org_id}` (API_SPECIFICATION.md §8.1).

The organisation of the path must be the active organisation of the request (`X-Organization-Id`,
already matched against an active membership): any other one answers `404`, like an unknown
organisation (INV-5, API-02). Every member reads the details and the public profile; `settings`
only with `org.settings.manage` exercised with its second factor (SEC-01), otherwise it is left
out rather than refused, so that the member still reads the rest.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.identity.repositories import organizations
from kimoko.modules.identity.repositories.organizations import OrganizationDetail

# API-04: actions on the organisation the interface may offer (E1.6 shows "Membres").
ORGANIZATION_ACTIONS: Final[Mapping[str, Permission]] = {
    "manage_members": Permission.ORG_MEMBERS_MANAGE,
    "manage_settings": Permission.ORG_SETTINGS_MANAGE,
}


@dataclass(frozen=True, slots=True)
class OrganizationView:
    detail: OrganizationDetail
    settings: Mapping[str, object] | None
    can: Mapping[str, bool]


class OrganizationService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get(self, policy: AccessPolicy, organization_id: UUID) -> OrganizationView:
        context = policy.context
        if context.organization_id != organization_id:
            raise NotFoundError()
        async with UnitOfWork(self._sessions, context.db_scope()) as uow:
            detail = await organizations.detail(uow.session, organization_id)
        if detail is None:  # pragma: no cover - the active membership references it
            raise NotFoundError()
        settings = detail.settings if _may(policy, Permission.ORG_SETTINGS_MANAGE) else None
        return OrganizationView(
            detail=detail, settings=settings, can=policy.can_map(ORGANIZATION_ACTIONS)
        )


def _may(policy: AccessPolicy, permission: Permission) -> bool:
    """`require` without its refusal: includes the second factor, unlike `can`."""
    try:
        policy.require(permission)
    except KimokoError as refused:
        if refused.code in (ErrorCode.FORBIDDEN_ACTION, ErrorCode.MFA_REQUIRED):
            return False
        raise
    return True
