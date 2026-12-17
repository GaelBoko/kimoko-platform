"""Purge of the objects of the archive that no record references (E5.7a; ARCHITECTURE.md §13.4,
ADR 0028, 0037). The only deletion the archive ever sees.

Two passes. The first lists the archive and finds the orphans, organisation by organisation under
RLS; any error there ends the run with nothing deleted, as does finding more than `limit`. The
second deletes them one by one, each checked again and journalled (`ORPHAN_PURGED`) in the
transaction that deletes it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Collection
from typing import Final, Protocol
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.storage.domain.orphans import (
    MAX_ORPHANS,
    MIN_AGE,
    ArchiveVersion,
    TooManyOrphansError,
    owner_of,
)
from kimoko.modules.storage.repositories import files

__all__ = ["ArchiveSweeper", "OrphanSweep"]

_log = structlog.get_logger(__name__)
_ACTOR: Final = AuditActor.system_actor("system:orphan_sweep")
_BATCH: Final = 500


class ArchiveSweeper(Protocol):
    def versions(self) -> AsyncIterator[ArchiveVersion]: ...

    async def delete_version(self, version: ArchiveVersion) -> None: ...


class OrphanSweep:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        sweeper: ArchiveSweeper,
        *,
        limit: int = MAX_ORPHANS,
    ) -> None:
        self._sessions = sessions
        self._sweeper = sweeper
        self._limit = limit

    async def run(self, organization_ids: Collection[UUID]) -> int:
        """Delete the orphans of these organisations; returns how many versions were deleted."""
        orphans = await self._find(frozenset(organization_ids))
        if len(orphans) > self._limit:
            _log.error("orphan_sweep_aborted", found=len(orphans), limit=self._limit)
            raise TooManyOrphansError(
                f"{len(orphans)} orphans found, more than {self._limit}: nothing deleted"
            )
        deleted = 0
        for organization_id, page_id, version in orphans:
            deleted += await self._purge(organization_id, page_id, version)
        _log.info("orphan_sweep_done", deleted=deleted)
        return deleted

    async def _find(
        self, organizations: frozenset[UUID]
    ) -> list[tuple[UUID, UUID, ArchiveVersion]]:
        cutoff = clock.now() - MIN_AGE
        old: dict[UUID, list[tuple[UUID, ArchiveVersion]]] = {}
        async for version in self._sweeper.versions():
            owner = owner_of(version.key)
            if owner is None or owner[0] not in organizations or version.written_at > cutoff:
                continue
            old.setdefault(owner[0], []).append((owner[1], version))
        found: list[tuple[UUID, UUID, ArchiveVersion]] = []
        for organization_id, candidates in old.items():
            async with UnitOfWork(self._sessions, DbScope.for_organization(organization_id)) as uow:
                for at in range(0, len(candidates), _BATCH):
                    batch = candidates[at : at + _BATCH]
                    kept = await files.referenced_archive_keys(
                        uow.session, organization_id, [v.key for _, v in batch]
                    )
                    found.extend(
                        (organization_id, page_id, v) for page_id, v in batch if v.key not in kept
                    )
        return found

    async def _purge(self, organization_id: UUID, page_id: UUID, version: ArchiveVersion) -> int:
        async with UnitOfWork(self._sessions, DbScope.for_organization(organization_id)) as uow:
            if await files.referenced_archive_keys(uow.session, organization_id, [version.key]):
                return 0  # recorded since the first pass
            await AuditLog().append(
                uow,
                _ACTOR,
                AuditOperation.ORPHAN_PURGED,
                "page",
                page_id,
                {"object_key": version.key, "version_id": version.version_id},
            )
            await self._sweeper.delete_version(version)  # a refusal rolls the entry back
        return 1
