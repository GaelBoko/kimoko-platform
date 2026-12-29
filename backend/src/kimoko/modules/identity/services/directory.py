"""Organisations seen by platform tasks and commands (DATABASE_DESIGN.md §4.5).

`organization` is a global table: it is read in the platform scope (DB-04), which sees no
content table. Used by the tasks that iterate over the organisations (`audit verify`, E2.2a) to
open one transaction per organisation. Not an HTTP use case: no permission check here, the
callers are operator commands and system tasks.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.identity.repositories import organizations
from kimoko.modules.identity.repositories.organizations import (
    OrganizationRecord,
    OrganizationSummary,
)


class OrganizationDirectory:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def by_slug(self, slug: str) -> OrganizationRecord | None:
        async with UnitOfWork(self._sessions, DbScope.for_platform()) as uow:
            return await organizations.by_slug(uow.session, slug)

    async def all(self) -> list[OrganizationRecord]:
        async with UnitOfWork(self._sessions, DbScope.for_platform()) as uow:
            return await organizations.all_organizations(uow.session)

    async def summaries(self) -> list[OrganizationSummary]:
        """Identifier, slug, name and canary mark of every organisation (E13.5b)."""
        async with UnitOfWork(self._sessions, DbScope.for_platform()) as uow:
            return await organizations.summaries(uow.session)
