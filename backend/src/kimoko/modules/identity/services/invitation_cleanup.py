"""Purge of expired invitations (`identity.cleanup_invitations`; ADR 0016, DEPLOYMENT.md §19).

A platform task that crosses organisations (DATABASE_DESIGN.md §4.5): it lists them in the
platform scope, then opens one transaction per organisation, under its RLS. Only pending
invitations past their deadline go (`trg_invitation_purge_only` refuses any other): accepted
ones stay with the membership they created. Expired invitations were already ignored by every
read; the journal keeps `USER_INVITED` (identifiers only), nothing else refers to them.

No journal entry: a retention purge, like those of the outbox, with no operation in the
catalogue (DOMAIN_MODEL.md §12). Logged as a count, never an address (SEC-06).
"""

from __future__ import annotations

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.identity.repositories import invitations
from kimoko.modules.identity.services.directory import OrganizationDirectory

_log = structlog.get_logger(__name__)


class InvitationCleanup:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def run(self) -> int:
        """Delete the expired pending invitations of every organisation; returns how many."""
        total = 0
        for organization in await OrganizationDirectory(self._sessions).all():
            scope = DbScope.for_organization(organization.id)
            async with UnitOfWork(self._sessions, scope) as uow:
                deleted = await invitations.delete_expired(
                    uow.session, organization.id, clock.now()
                )
            if deleted:
                _log.info(
                    "invitations_purged", organization_id=str(organization.id), deleted=deleted
                )
            total += deleted
        return total
