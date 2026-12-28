"""The reports of the visitors, between the two zones (E12.2a, ADR 0086; DATABASE_DESIGN.md §12,
§16): read and delete `pub.incoming_report` (`publisher_writer`), file `app.publication_report`
(`app_rw`, RLS of the organisation). Static SQL, every value a parameter."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["IncomingReport", "delete_incoming", "file_report", "incoming_reports"]

# The organisation of a report is that of its publication in `pub`: an id the publisher wrote.
_INCOMING: Final = text(
    "SELECT r.id, r.publication_id, p.organization_id, r.public_page_number, r.reason,"
    " r.message, r.reporter_contact, r.created_at FROM pub.incoming_report r"
    " LEFT JOIN pub.publication p ON p.id = r.publication_id"
    " ORDER BY r.created_at, r.id LIMIT :limit"
)
_DELETE: Final = text("DELETE FROM pub.incoming_report WHERE id = :id")
# The same id as the public row: a report filed twice is filed once.
_FILE: Final = text(
    "INSERT INTO app.publication_report (id, organization_id, publication_id, public_page_number,"
    " reason, message, reporter_contact_enc, created_at) VALUES (:id, :org, :publication,"
    " :number, CAST(:reason AS app.report_reason), :message, :contact, :at)"
    " ON CONFLICT (id) DO NOTHING RETURNING id"
)


@dataclass(frozen=True, slots=True)
class IncomingReport:
    id: UUID
    publication_id: UUID
    organization_id: UUID | None  # None: the publication is no longer in `pub`
    page_number: int | None
    reason: str
    message: str | None
    contact: str | None
    created_at: datetime


async def incoming_reports(session: AsyncSession, *, limit: int) -> list[IncomingReport]:
    rows = await session.execute(_INCOMING, {"limit": limit})
    return [
        IncomingReport(
            id=UUID(str(row[0])),
            publication_id=UUID(str(row[1])),
            organization_id=None if row[2] is None else UUID(str(row[2])),
            page_number=row[3],
            reason=str(row[4]),
            message=row[5],
            contact=row[6],
            created_at=row[7],
        )
        for row in rows
    ]


async def delete_incoming(session: AsyncSession, report_ids: Sequence[UUID]) -> None:
    for report_id in report_ids:
        await session.execute(_DELETE, {"id": report_id})


async def file_report(
    session: AsyncSession,
    report: IncomingReport,
    *,
    organization_id: UUID,
    sealed_contact: bytes | None,
) -> bool:
    """True when the report is new in the private base; False on a replay."""
    filed = await session.execute(
        _FILE,
        {
            "id": report.id,
            "org": organization_id,
            "publication": report.publication_id,
            "number": report.page_number,
            "reason": report.reason,
            "message": report.message,
            "contact": sealed_contact,
            "at": report.created_at,
        },
    )
    return filed.scalar_one_or_none() is not None
