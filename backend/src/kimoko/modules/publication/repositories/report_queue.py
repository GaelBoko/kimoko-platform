"""The queue of reports of an organisation (DATABASE_DESIGN.md §12; E12.2b, ADR 0086).

`publication_report` is filled by the publisher (E12.2a). Here the administrator reads it and
handles a report: `handled_by`, `handled_at`, `resolution`, and the contact of the visitor erased
(`reporter_contact_enc` null, SEC-16), the only columns `app_rw` may update. The contact is never
read here. The right comes from `AccessPolicy.filter_query` in the statement (INV-4), RLS isolates
the organisations (INV-5).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import (
    DateTime,
    Integer,
    LargeBinary,
    Select,
    String,
    Uuid,
    column,
    select,
    table,
    tuple_,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.publication.domain.reports import ReportReason, ReportState

__all__ = ["ReportRow", "list_reports", "mark_handled", "read_report"]

_report = table(
    "publication_report",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("publication_id", Uuid),
    column("public_page_number", Integer),
    column("reason", String),
    column("message", String),
    column("reporter_contact_enc", LargeBinary),
    column("created_at", DateTime(timezone=True)),
    column("handled_by", Uuid),
    column("handled_at", DateTime(timezone=True)),
    column("resolution", String),
    schema="app",
)

_COLUMNS: Final = (
    _report.c.id,
    _report.c.publication_id,
    _report.c.public_page_number,
    _report.c.reason,
    _report.c.message,
    _report.c.created_at,
    _report.c.handled_by,
    _report.c.handled_at,
    _report.c.resolution,
)


@dataclass(frozen=True, slots=True)
class ReportRow:
    id: UUID
    publication_id: UUID
    public_page_number: int | None
    reason: ReportReason
    message: str | None
    created_at: datetime
    handled_by: UUID | None
    handled_at: datetime | None
    resolution: str | None


def _row(values: tuple[object, ...]) -> ReportRow:
    return ReportRow(*values)  # type: ignore[arg-type]  # the columns of `_COLUMNS`, in order


async def list_reports(
    session: AsyncSession,
    organization_id: UUID,
    restrict: Callable[[Select[tuple[object, ...]]], Select[tuple[object, ...]]],
    *,
    state: ReportState,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[ReportRow]:
    """Oldest first: a queue. `restrict` is the caller's `filter_query`, applied to the statement
    before ordering and paging (INV-4)."""
    query: Select[tuple[object, ...]] = select(*_COLUMNS).where(
        _report.c.organization_id == organization_id
    )
    if state is ReportState.OPEN:
        query = query.where(_report.c.handled_at.is_(None))
    else:
        query = query.where(_report.c.handled_at.is_not(None))
    query = restrict(query)
    if after is not None:
        query = query.where(tuple_(_report.c.created_at, _report.c.id) > tuple_(*after))
    query = query.order_by(_report.c.created_at, _report.c.id).limit(limit)
    return [_row(tuple(row)) for row in await session.execute(query)]


async def read_report(
    session: AsyncSession, organization_id: UUID, report_id: UUID, *, lock: bool = False
) -> ReportRow | None:
    query = select(*_COLUMNS).where(
        _report.c.organization_id == organization_id, _report.c.id == report_id
    )
    if lock:
        query = query.with_for_update()
    row = (await session.execute(query)).one_or_none()
    return None if row is None else _row(tuple(row))


async def mark_handled(
    session: AsyncSession,
    organization_id: UUID,
    report_id: UUID,
    *,
    handled_by: UUID,
    handled_at: datetime,
    resolution: str,
) -> None:
    """Handled once (the caller checked it under the lock); the contact erased (SEC-16)."""
    await session.execute(
        update(_report)
        .where(_report.c.organization_id == organization_id, _report.c.id == report_id)
        .values(
            handled_by=handled_by,
            handled_at=handled_at,
            resolution=resolution,
            reporter_contact_enc=None,
        )
    )
