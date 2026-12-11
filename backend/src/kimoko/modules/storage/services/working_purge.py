"""Purge of the files of `working` that nothing needs any more (E5.7b; ADR 0038): a preview never
confirmed, the copy left behind by an archived page, a file whose block or draft is gone.

A file goes only if no block, page or consent points at it and, for an upload, if nobody sent it
again recently. Each one is locked, checked again, marked `purged_at`, journalled and removed in
its own transaction; the record itself stays.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Final, Protocol
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.storage.domain.keys import Bucket, FileRole
from kimoko.modules.storage.domain.object_store import ObjectStore
from kimoko.modules.storage.domain.working_purge import MAX_PURGED, PURGE_AFTER
from kimoko.modules.storage.repositories import files

__all__ = ["FileUse", "WorkingPurge"]

_log = structlog.get_logger(__name__)
_ACTOR: Final = AuditActor.system_actor("system:working_purge")
_BATCH: Final = 500


class FileUse(Protocol):
    """Port filled above `storage`: which of these files are still needed."""

    async def referenced(
        self, uow: UnitOfWork, organization_id: UUID, file_ids: Sequence[UUID]
    ) -> set[UUID]: ...

    async def uploaded_since(
        self, uow: UnitOfWork, organization_id: UUID, file_ids: Sequence[UUID], since: datetime
    ) -> set[UUID]: ...


class WorkingPurge:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        store: ObjectStore,
        use: FileUse,
        *,
        limit: int = MAX_PURGED,
    ) -> None:
        self._sessions = sessions
        self._store = store
        self._use = use
        self._limit = limit
        self._audit = AuditLog()

    async def run(self, organization_ids: Collection[UUID]) -> int:
        """Purge what these organisations no longer need; returns how many objects went."""
        now = clock.now()
        purged = 0
        for organization_id in organization_ids:
            for role, delay in PURGE_AFTER.items():
                purged += await self._role(organization_id, role, now - delay, self._limit - purged)
                if purged >= self._limit:
                    _log.warning("working_purge_limit_reached", limit=self._limit)
                    return purged
        _log.info("working_purge_done", purged=purged)
        return purged

    async def _role(
        self, organization_id: UUID, role: FileRole, before: datetime, room: int
    ) -> int:
        scope = DbScope.for_organization(organization_id)
        after = UUID(int=0)
        purged = 0
        while purged < room:
            async with UnitOfWork(self._sessions, scope) as uow:
                batch = await files.purgeable(
                    uow.session, organization_id, role, before=before, after=after, limit=_BATCH
                )
                if not batch:
                    break
                ids = [f.id for f in batch]
                needed = await self._needed(uow, organization_id, ids, before)
            after = batch[-1].id
            for file_id in ids:
                if purged < room and file_id not in needed:
                    purged += await self._purge(organization_id, file_id, before)
        return purged

    async def _needed(
        self, uow: UnitOfWork, organization_id: UUID, ids: Sequence[UUID], since: datetime
    ) -> set[UUID]:
        referenced = await self._use.referenced(uow, organization_id, ids)
        return referenced | await self._use.uploaded_since(uow, organization_id, ids, since)

    async def _purge(self, organization_id: UUID, file_id: UUID, before: datetime) -> int:
        async with UnitOfWork(self._sessions, DbScope.for_organization(organization_id)) as uow:
            # Waits for whoever is attaching or rewriting the file, then looks again.
            file = await files.lock(uow.session, organization_id, file_id)
            if (
                file is None
                or file.bucket is not Bucket.WORKING
                or file.purged_at is not None
                or await self._needed(uow, organization_id, [file_id], before)
            ):
                return 0
            await files.set_purged(uow.session, organization_id, file_id, clock.now())
            await self._audit.append(
                uow,
                _ACTOR,
                AuditOperation.WORKING_FILE_PURGED,
                "file_object",
                file_id,
                {"role": file.role.value},
            )
            # Last: if the store refuses, nothing is recorded and the next run tries again.
            await self._store.delete(Bucket.WORKING, file.object_key)
        return 1
