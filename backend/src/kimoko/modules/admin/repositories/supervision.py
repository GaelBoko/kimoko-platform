"""Calls of the supervision functions (DATABASE_DESIGN.md §15.3, DB-25; E13.5b, ADR 0094).

`app.platform_anomalies` and `app.platform_pilot_metrics` are `SECURITY DEFINER`: they refuse to
run outside the platform scope, count each organisation under its own RLS and restore the
platform scope before returning. They return an organisation identifier and integers only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["AnomalyCounts", "PilotCounts", "anomalies", "pilot_metrics"]


@dataclass(frozen=True, slots=True)
class AnomalyCounts:
    organization_id: UUID
    checks_failed: int
    checks_uncertain: int
    reports_open: int
    fixity_failures: int


@dataclass(frozen=True, slots=True)
class PilotCounts:
    organization_id: UUID
    archived_pages: int
    active_members: int


_ANOMALIES = text(
    "SELECT organization_id, checks_failed, checks_uncertain, reports_open, fixity_failures"
    " FROM app.platform_anomalies(:since)"
)
_METRICS = text(
    "SELECT organization_id, archived_pages, active_members FROM app.platform_pilot_metrics()"
)


async def anomalies(session: AsyncSession, since: datetime) -> list[AnomalyCounts]:
    rows = await session.execute(_ANOMALIES, {"since": since})
    return [
        AnomalyCounts(
            organization_id=row.organization_id,
            checks_failed=row.checks_failed,
            checks_uncertain=row.checks_uncertain,
            reports_open=row.reports_open,
            fixity_failures=row.fixity_failures,
        )
        for row in rows
    ]


async def pilot_metrics(session: AsyncSession) -> list[PilotCounts]:
    rows = await session.execute(_METRICS)
    return [
        PilotCounts(
            organization_id=row.organization_id,
            archived_pages=row.archived_pages,
            active_members=row.active_members,
        )
        for row in rows
    ]
