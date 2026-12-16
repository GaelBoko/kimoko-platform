"""Ask for the recognised text of archived pages to be made again (E6.4; `ingestion.rerun_ocr`).

A command, not an event of the page: `PageArchived` is not announced again (it would start the
derivatives again too, and say a page was archived twice). For each page a
`PageRecognitionRequested` goes to the outbox with one journal entry, in the same transaction;
`ingestion.rerun_ocr` then runs `PageRecognition`, which adds a text only for an engine or a version
that has not read the block yet. Asking again with the same engines changes nothing (idempotent).

The command reads no content: it lists identifiers (`documents.list_archived_page_ids`: archived
pages of the organisation only, never a draft or a withdrawn page) and queues them, a batch of pages
per transaction. It gives the platform operator no access to private content (INV-5).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.events import Outbox
from kimoko.modules.documents.api import list_archived_page_ids
from kimoko.modules.ingestion.events import PageRecognitionRequested

__all__ = ["BATCH_SIZE", "RecognitionRequests", "RequestReport"]

BATCH_SIZE: Final = 100
SYSTEM_ACTOR = "system:recognition-cli"


@dataclass(frozen=True, slots=True)
class RequestReport:
    pages: int  # archived pages asked for (or that would be, with `dry_run`)
    dry_run: bool


class RecognitionRequests:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        audit: AuditLog | None = None,
        outbox: Outbox | None = None,
    ) -> None:
        self._sessions = sessions
        self._audit = audit or AuditLog()
        self._outbox = outbox or Outbox()

    async def request(
        self,
        organization_id: UUID,
        *,
        document_id: UUID | None = None,
        page_id: UUID | None = None,
        limit: int | None = None,
        dry_run: bool = False,
        batch_size: int = BATCH_SIZE,
    ) -> RequestReport:
        """Queue the archived pages of the organisation (all, one document, or one page), at most
        `limit` of them, `batch_size` pages per transaction."""
        actor = AuditActor.system_actor(SYSTEM_ACTOR)
        total, after = 0, None
        while limit is None or total < limit:
            size = batch_size if limit is None else min(batch_size, limit - total)
            async with UnitOfWork(self._sessions, DbScope.for_organization(organization_id)) as uow:
                batch = await list_archived_page_ids(
                    uow,
                    organization_id,
                    document_id=document_id,
                    page_id=page_id,
                    after=after,
                    limit=size,
                )
                if not dry_run:
                    for page in batch:
                        await self._queue(uow, actor, page)
            total += len(batch)
            if len(batch) < size:
                break
            after = batch[-1]
        return RequestReport(total, dry_run)

    async def _queue(self, uow: UnitOfWork, actor: AuditActor, page_id: UUID) -> None:
        await self._audit.append(
            uow,
            actor,
            AuditOperation.PAGE_RECOGNITION_REQUESTED,
            "page",
            page_id,
            {"page_id": str(page_id)},
        )
        await self._outbox.add(uow, actor, PageRecognitionRequested(page_id=page_id))
