"""The reports of the visitors (API_SPECIFICATION.md §10.3; E12.2a, ADR 0086).

`reportable_publication` reads what the public zone shows (an active, unexpired publication and,
when a page is named, a page of it that is not a withdrawn notice); `insert_report` writes the
only row `public_reader` may write (ARCH-07). Static SQL, every value a parameter.
"""

from __future__ import annotations

from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["insert_report", "reportable_publication"]

_PUBLICATION: Final = text(
    "SELECT p.id FROM pub.publication p JOIN pub.organization o ON o.id = p.organization_id"
    " WHERE o.slug = :org AND p.slug = :slug AND p.is_active"
    " AND (p.expires_at IS NULL OR p.expires_at > :now)"
    " AND (CAST(:number AS integer) IS NULL OR EXISTS (SELECT 1 FROM pub.page g"
    " WHERE g.publication_id = p.id AND g.number = :number AND NOT g.is_withdrawn_notice))"
)
_INSERT: Final = text(
    "INSERT INTO pub.incoming_report (id, publication_id, public_page_number, reason, message,"
    " reporter_contact, created_at) VALUES (:id, :publication, :number, :reason, :message,"
    " :contact, :at)"
)


async def reportable_publication(
    session: AsyncSession, org: str, slug: str, page_number: int | None, *, now: datetime
) -> UUID | None:
    params = {"org": org, "slug": slug, "number": page_number, "now": now}
    found = (await session.execute(_PUBLICATION, params)).scalar_one_or_none()
    return None if found is None else UUID(str(found))


async def insert_report(
    session: AsyncSession,
    *,
    report_id: UUID,
    publication_id: UUID,
    page_number: int | None,
    reason: str,
    message: str | None,
    contact: str | None,
    at: datetime,
) -> None:
    await session.execute(
        _INSERT,
        {
            "id": report_id,
            "publication": publication_id,
            "number": page_number,
            "reason": reason,
            "message": message,
            "contact": contact,
            "at": at,
        },
    )
