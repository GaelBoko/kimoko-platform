"""The platform roles read aggregates of every organisation, never a content (E13.5b, ADR 0094;
SECURITY_MODEL.md §5.3; INV-4, INV-5, INV-9).

- `anomalies` (`GET /platform/anomalies`): `audit.read`, grant `aggregate` (central_supervisor);
- `metrics` (`GET /platform/metrics`): `platform.metrics.read` (both platform roles).

The permission is checked first (second factor of the platform roles: SEC-01), then the
`SECURITY DEFINER` function runs in the platform scope (DB-04); slug, name and canary mark come
from the global table `organization`, read after it, so every counted organisation is named. The
canary organisation is counted like the others and marked `is_canary` (ADR 0082). Nothing is
journalled: a read (SECURITY_MODEL.md §11), and the technical logs carry no count.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, i18n
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.admin.domain.supervision import PLATFORM_AGGREGATES, anomaly_window_start
from kimoko.modules.admin.repositories import supervision
from kimoko.modules.admin.repositories.supervision import AnomalyCounts, PilotCounts
from kimoko.modules.identity.api import OrganizationDirectory, OrganizationSummary

__all__ = ["AnomaliesView", "Named", "PlatformSupervisionService"]


@dataclass(frozen=True, slots=True)
class Named[T]:
    organization: OrganizationSummary
    counts: T


@dataclass(frozen=True, slots=True)
class AnomaliesView:
    since: datetime
    items: Sequence[Named[AnomalyCounts]]


class PlatformSupervisionService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def anomalies(self, policy: AccessPolicy, since: datetime | None) -> AnomaliesView:
        policy.require(Permission.AUDIT_READ, PLATFORM_AGGREGATES)
        start = anomaly_window_start(since, clock.now())
        if start is None:
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR,
                field_errors=(
                    FieldError("since", "INVALID", i18n.translate("validation.INVALID")),
                ),
            )
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            rows = await supervision.anomalies(uow.session, start)
        return AnomaliesView(start, await self._named(rows))

    async def metrics(self, policy: AccessPolicy) -> Sequence[Named[PilotCounts]]:
        policy.require(Permission.PLATFORM_METRICS_READ, PLATFORM_AGGREGATES)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            rows = await supervision.pilot_metrics(uow.session)
        return await self._named(rows)

    async def _named[T: (AnomalyCounts, PilotCounts)](self, rows: Sequence[T]) -> list[Named[T]]:
        directory = {o.id: o for o in await OrganizationDirectory(self._sessions).summaries()}
        return [Named(directory[row.organization_id], row) for row in rows]
