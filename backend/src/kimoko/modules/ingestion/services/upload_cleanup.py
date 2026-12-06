"""Abandoned uploads (E3.3c; H-24): a multipart upload nobody completed in 24 h is cancelled, so
the store frees its parts. The row stays (`app_rw` cannot delete it, DB-09); only the last days
are looked at, `abort` being idempotent."""

from __future__ import annotations

from datetime import timedelta

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.identity.api import OrganizationDirectory
from kimoko.modules.storage.api import Bucket, ObjectStore

__all__ = ["UploadCleanup"]

_log = structlog.get_logger(__name__)
WINDOW = timedelta(days=3)

_ABANDONED = text(
    "SELECT working_key, s3_upload_id FROM app.upload"
    " WHERE organization_id = :org AND completed_at IS NULL"
    " AND expires_at <= :now AND expires_at > :since"
)


class UploadCleanup:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], store: ObjectStore) -> None:
        self._sessions = sessions
        self._store = store

    async def run(self) -> int:
        """Cancel the abandoned multipart uploads of every organisation; returns how many."""
        now = clock.now()
        cancelled = 0
        for organization in await OrganizationDirectory(self._sessions).all():
            async with UnitOfWork(self._sessions, DbScope.for_organization(organization.id)) as uow:
                rows = (
                    await uow.session.execute(
                        _ABANDONED, {"org": organization.id, "now": now, "since": now - WINDOW}
                    )
                ).all()
            for row in rows:
                try:
                    await self._store.abort_multipart(
                        Bucket.WORKING, row.working_key, row.s3_upload_id
                    )
                    cancelled += 1
                except Exception:  # an already cancelled upload is not an error
                    _log.info("upload_abort_skipped", organization_id=str(organization.id))
        return cancelled
