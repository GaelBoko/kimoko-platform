"""Integrity sweep of the archived pages, copy by copy (E13.2a; ADR 0092, SECURITY_MODEL.md §9.4,
DB-06; INV-1, INV-6).

The daily run checks, on one copy, the `ceil(N / 30)` archived pages of an organisation checked
least recently on that copy (never checked first): each page comes back about once a month. A page
is checked in its own transaction (`SealVerification.sweep`: the lock of its verification, every
file hashed again, one `fixity_check` and one journal entry per file, `FixityFailed` for a missing,
unreadable or altered one). Withdrawn pages are not listed, and one named on purpose is skipped:
nothing sealed is left to compare with, sometimes no key either (H-02).

The sweep reads and records, never writes an object: the replica is read with a read-only account.
A page whose check cannot run is logged and counted; the next pages are checked.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.archiving.services.verification import SealVerification
from kimoko.modules.documents.api import list_archived_page_ids

__all__ = ["DAYS", "SWEEP_ACTOR", "ArchiveFixitySweep", "SweepReport"]

DAYS: Final = 30  # every archived page is checked once in this many daily runs, on each copy
SWEEP_ACTOR: Final = AuditActor.system_actor("system:fixity_sweep")
_BATCH: Final = 500
_NEVER: Final = datetime.min.replace(tzinfo=UTC)

_log = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class SweepReport:
    copy_location: str
    pages: int  # pages checked
    failed: int  # pages with at least one file missing, unreadable, altered or unchecked
    skipped: int  # pages withdrawn: nothing to compare with
    errors: int  # pages whose check could not run at all

    @property
    def ok(self) -> bool:
        return self.failed == 0 and self.errors == 0


class ArchiveFixitySweep:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        verification: SealVerification,
        *,
        actor: AuditActor = SWEEP_ACTOR,
    ) -> None:
        self._sessions = sessions
        self._verification = verification
        self._actor = actor

    @property
    def copy_location(self) -> str:
        return self._verification.copy_location

    async def run(
        self, organization_id: UUID, *, page_ids: Sequence[UUID] | None = None
    ) -> SweepReport:
        """Check `page_ids`, or the share of the day when `None`."""
        pages = list(page_ids) if page_ids is not None else await self.due(organization_id)
        failed = skipped = errors = 0
        for page_id in pages:
            try:
                async with UnitOfWork(
                    self._sessions, DbScope.for_organization(organization_id)
                ) as uow:
                    intact = await self._verification.sweep(
                        uow, self._actor, organization_id, page_id
                    )
            except Exception:  # this page only: the next ones are still checked
                errors += 1
                _log.warning(
                    "fixity_sweep_page_error",
                    page_id=str(page_id),
                    copy_location=self.copy_location,
                )
                continue
            if intact is None:
                skipped += 1
            elif not intact:
                failed += 1
        report = SweepReport(
            self.copy_location, len(pages) - skipped - errors, failed, skipped, errors
        )
        _log.info(
            "fixity_sweep_done",
            organization_id=str(organization_id),
            copy_location=report.copy_location,
            pages=report.pages,
            failed=report.failed,
            skipped=report.skipped,
            errors=report.errors,
        )
        return report

    async def due(self, organization_id: UUID, *, every: bool = False) -> list[UUID]:
        """The archived pages to check today on this copy, least recently checked first; all of
        them with `every`."""
        async with UnitOfWork(self._sessions, DbScope.for_organization(organization_id)) as uow:
            archived: list[UUID] = []
            after: UUID | None = None
            while True:
                batch = await list_archived_page_ids(
                    uow, organization_id, after=after, limit=_BATCH
                )
                archived += batch
                if len(batch) < _BATCH:
                    break
                after = batch[-1]
            checked: dict[UUID, datetime | None] = {}
            for at in range(0, len(archived), _BATCH):
                checked |= await self._verification.last_checked(
                    uow, organization_id, archived[at : at + _BATCH]
                )
        ordered = sorted(archived, key=lambda page: (checked.get(page) or _NEVER, page))
        return ordered if every else ordered[: math.ceil(len(ordered) / DAYS)]
