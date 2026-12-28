"""Collect the visitors' reports (H-12, ARCH-07; E12.2a, ADR 0086): the periodic task
`publication.collect_incoming_reports` of the publisher.

`public-api` may only insert a report into `pub.incoming_report`; the publisher is the only
code that reads it back. For each row, oldest first:

1. Its organisation is that of its publication in `pub` (an id the publisher wrote). A row whose
   publication is gone from `pub`, or unknown in the private base, is deleted and logged
   (identifiers only).
2. In one private transaction of that organisation (RLS, INV-5): the report is filed in
   `app.publication_report` under the same id (a run replayed files nothing twice), the contact
   sealed with the organisation's key (DB-13), the message kept as written; then the history
   `REPORTED`, the journal `PUBLICATION_REPORTED` and a notification to each `org_admin` — none of
   them holds the message or the contact (INV-6, SECURITY_MODEL.md §11).
3. Then the public row is deleted: the contact leaves the public zone (SEC-16). A crash between
   2 and 3 only leaves a row the next run deletes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.notifications import Notifier, notification_kind
from kimoko.modules.identity.api import organization_administrators
from kimoko.modules.publication.publisher.repositories import reports as repository
from kimoko.modules.publication.publisher.repositories.reports import IncomingReport
from kimoko.modules.publication.publisher.zone import PublicZone
from kimoko.modules.publication.repositories import publications
from kimoko.modules.storage.api import OrganizationKeys

__all__ = [
    "BATCH",
    "REPORTED",
    "REPORTS_ACTOR",
    "CollectedReports",
    "collect_incoming_reports",
    "contact_context",
]

REPORTS_ACTOR: Final = AuditActor.system_actor("system:publication-reports")
REPORTED: Final = notification_kind("publication_reported")
BATCH: Final = 200  # rows per run; the next run (5 minutes later) takes the rest
_CONTACT_CONTEXT: Final = b"publication_report.reporter_contact\x00"
_log = structlog.get_logger(__name__)


def contact_context(report_id: UUID) -> bytes:
    """Where a sealed contact lives (bound to its report: a value moved elsewhere fails)."""
    return _CONTACT_CONTEXT + report_id.bytes


@dataclass(frozen=True, slots=True)
class CollectedReports:
    filed: int = 0
    replayed: int = 0
    dropped: int = 0


async def collect_incoming_reports(
    sessions: async_sessionmaker[AsyncSession],
    zone: PublicZone,
    keys: OrganizationKeys,
    *,
    limit: int = BATCH,
) -> CollectedReports:
    async with zone.transaction() as public:
        rows = await repository.incoming_reports(public, limit=limit)
    filed = replayed = dropped = 0
    for row in rows:
        outcome = await _file(sessions, keys, row)
        async with zone.transaction() as public:
            await repository.delete_incoming(public, [row.id])
        if outcome is None:
            dropped += 1
            _log.warning(
                "incoming_report_dropped",
                report_id=str(row.id),
                publication_id=str(row.publication_id),
            )
        elif outcome:
            filed += 1
        else:
            replayed += 1
    result = CollectedReports(filed, replayed, dropped)
    _log.info("incoming_reports_collected", filed=filed, replayed=replayed, dropped=dropped)
    return result


async def _file(
    sessions: async_sessionmaker[AsyncSession], keys: OrganizationKeys, row: IncomingReport
) -> bool | None:
    """True: filed; False: already filed (replay); None: no publication to file it for."""
    if row.organization_id is None:
        return None
    org = row.organization_id
    async with UnitOfWork(sessions, DbScope.for_organization(org)) as uow:
        publication = await publications.read_publication(uow.session, org, row.publication_id)
        if publication is None:
            return None
        sealed = (
            None
            if row.contact is None
            else await keys.seal(uow, org, row.contact.encode(), context=contact_context(row.id))
        )
        if not await repository.file_report(
            uow.session, row, organization_id=org, sealed_contact=sealed
        ):
            return False
        details = {
            "report_id": str(row.id),
            "reason": row.reason,
            "public_page_number": row.page_number,
            "has_message": row.message is not None,
            "has_contact": row.contact is not None,
        }
        await publications.insert_history(
            uow.session,
            organization_id=org,
            request_id=publication.request_id,
            publication_id=publication.id,
            event=publications.REPORTED,
            at=clock.now(),
            details=details,
        )
        await AuditLog().append(
            uow,
            REPORTS_ACTOR,
            AuditOperation.PUBLICATION_REPORTED,
            "publication_report",
            row.id,
            {"publication_id": str(publication.id), **details},
        )
        notifier = Notifier()
        for admin in sorted(await organization_administrators(uow, org)):
            await notifier.notify(
                uow,
                REPORTS_ACTOR,
                recipient=admin,
                kind=REPORTED,
                object_type="publication_report",
                object_id=row.id,
                params={"reason": row.reason, "publication_id": str(publication.id)},
            )
    return True
