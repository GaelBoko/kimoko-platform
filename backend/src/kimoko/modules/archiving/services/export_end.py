"""The end of an export (E13.4b2, ADR 0093 §11; H-02, INV-6): expired, revoked or given up.

- `revoke` (`PageWithdrawn`): every `ready` export of the document, with or without erasure of the
  page (C11): the package was made when the page could still be read.
- `run`, daily, one transaction per export: `ready` past its `expires_at` becomes `expired`;
  `requested` for too long (no worker, store or keys out of reach, retries exhausted) becomes
  `failed`, so that its requester may ask again (C9). A request being built is locked: skipped.

The state comes first, the object second: a store that does not answer never keeps an export
downloadable. The daily run removes the packages that an earlier attempt left behind.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.hashing import JsonValue
from kimoko.modules.archiving.domain.export_limits import ExportLimits
from kimoko.modules.archiving.repositories import exports
from kimoko.modules.archiving.services.export_build import package_key
from kimoko.modules.identity.api import organization_settings
from kimoko.modules.storage.api import Bucket, FileRole, FileService, ObjectStore

__all__ = ["EXPIRY_ACTOR", "REVOCATION_ACTOR", "TIMED_OUT", "ExportEnd"]

EXPIRY_ACTOR: Final = AuditActor.system_actor("system:export-expiry")
REVOCATION_ACTOR: Final = AuditActor.system_actor("system:export-revocation")
TIMED_OUT: Final = "EXPORT_TIMED_OUT"

_log = structlog.get_logger(__name__)


class ExportEnd:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], store: ObjectStore) -> None:
        self._sessions, self._store = sessions, store
        self._files = FileService(store)
        self._audit = AuditLog()

    async def revoke(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        document_id: UUID,
        *,
        page_id: UUID,
        withdrawal_id: UUID,
    ) -> int:
        """In the transaction of the handler; the number of exports revoked."""
        rows = await exports.ready_of_document(uow.session, organization_id, document_id)
        for row in rows:
            await exports.mark_ended(
                uow.session, organization_id, row.id, state="revoked", at=clock.now()
            )
            details = {"page_id": str(page_id), "withdrawal_id": str(withdrawal_id)}
            await self._journal(
                uow, REVOCATION_ACTOR, AuditOperation.EXPORT_REVOKED, row, **details
            )
        await self._purge(uow, organization_id, [row.file_id for row in rows if row.file_id])
        _log.info("exports_revoked", document_id=str(document_id), count=len(rows))
        return len(rows)

    async def run(self, organization_ids: Iterable[UUID]) -> None:
        """A failure stops the run: the job fails, visibly, and the next one takes the rest."""
        for organization_id in organization_ids:
            scope = DbScope.for_organization(organization_id)
            async with UnitOfWork(self._sessions, scope) as uow:
                settings = await organization_settings(uow, organization_id)
                now = clock.now()
                before = now - ExportLimits.from_settings(settings).request_timeout
                due = await exports.due(uow.session, organization_id, now=now, before=before)
            ended = 0
            for export_id in due:
                async with UnitOfWork(self._sessions, scope) as uow:
                    ended += await self._end(uow, organization_id, export_id)
            async with UnitOfWork(self._sessions, scope) as uow:
                await self._purge_leftovers(uow, organization_id)
            if ended:
                _log.info("exports_ended", organization_id=str(organization_id), count=ended)

    async def _end(self, uow: UnitOfWork, organization_id: UUID, export_id: UUID) -> bool:
        row = await exports.read(
            uow.session, organization_id, export_id, lock=True, skip_locked=True
        )
        now = clock.now()
        if row is None:  # being built, or revoked, at this very moment
            return False
        if row.state == "requested":
            await exports.mark_failed(
                uow.session, organization_id, export_id, code=TIMED_OUT, at=now
            )
            await self._journal(
                uow, EXPIRY_ACTOR, AuditOperation.EXPORT_FAILED, row, error_code=TIMED_OUT
            )
            # What a build cut short may have written: no record points at it.
            await self._delete(package_key(organization_id, row.document_id, export_id))
            return True
        if row.state != "ready" or row.expires_at is None or row.file_id is None:
            return False  # ended since it was listed
        await exports.mark_ended(uow.session, organization_id, export_id, state="expired", at=now)
        expires_at = row.expires_at.isoformat()
        await self._journal(
            uow, EXPIRY_ACTOR, AuditOperation.EXPORT_EXPIRED, row, expires_at=expires_at
        )
        await self._purge(uow, organization_id, [row.file_id])
        return True

    async def _journal(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        operation: AuditOperation,
        row: exports.ExportRow,
        **details: JsonValue,
    ) -> None:
        entry = {"document_id": str(row.document_id), **details}
        await self._audit.append(uow, actor, operation, "document_export", row.id, entry)

    async def _purge_leftovers(self, uow: UnitOfWork, organization_id: UUID) -> None:
        stored = await self._files.unpurged(uow, organization_id, FileRole.EXPORT_PACKAGE)
        ended = await exports.ended_files(uow.session, organization_id, stored)
        await self._purge(uow, organization_id, ended)

    async def _purge(
        self, uow: UnitOfWork, organization_id: UUID, file_ids: Sequence[UUID]
    ) -> None:
        for file_id in file_ids:
            file = await self._files.get(uow, organization_id, file_id)
            if await self._delete(file.object_key):
                await self._files.mark_purged(uow, organization_id, file_id)

    async def _delete(self, key: str) -> bool:
        try:
            await self._store.delete(Bucket.WORKING, key)
        except Exception as error:  # whatever the store says, the export has ended
            _log.warning("export_purge_failed", error=type(error).__name__)
            return False
        return True
