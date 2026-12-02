"""Active organisation of a request (API_SPECIFICATION.md §3.1, SECURITY_MODEL.md §4.4, §7).

`X-Organization-Id` must match an **active** membership of the authenticated member: otherwise
`404 NOT_FOUND`, the same answer for an unknown organisation, another organisation and a
revoked membership (INV-5, API-02). Absent → `400 ORGANIZATION_REQUIRED`. The roles are read in
the database at each request, under the RLS of the requested organisation, never from the token.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.tenancy import TenantContext
from kimoko.modules.identity.repositories import memberships
from kimoko.modules.identity.services.authentication import AuthenticatedUser


class TenancyService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def organization_context(
        self, user: AuthenticatedUser, organization_id: UUID | None
    ) -> TenantContext:
        if organization_id is None:
            raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
        scope = DbScope.for_organization(organization_id, user.id)
        async with UnitOfWork(self._sessions, scope) as uow:
            roles = await memberships.active_roles(uow.session, organization_id, user.id)
        if roles is None:
            raise NotFoundError()
        return TenantContext.for_member(organization_id, user.id, roles, mfa=user.mfa)
