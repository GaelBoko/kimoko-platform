"""Integrity reports of the active organisation (E13.2b, ADR 0092; SECURITY_MODEL.md §5.3).

`fixity.read` (archivist, org_admin) is checked first. The report is computed from the
append-only `fixity_check` (no table of its own): a page of checks, newest first, and the
30-day coverage per copy. Only identifiers, copy name, date and outcome leave: no content.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.admin.repositories import fixity_reports as repository
from kimoko.modules.admin.repositories.fixity_reports import CopyCoverage, FixityRow

__all__ = ["COVERAGE_DAYS", "FixityReport", "FixityReportService"]

COVERAGE_DAYS: Final = 30  # SECURITY_MODEL.md §9: every copy checked at least every 30 days
PRIMARY: Final = "primary"


@dataclass(frozen=True, slots=True)
class FixityReport:
    items: list[FixityRow]
    next_cursor: str | None
    archive_files: int
    copies: list[CopyCoverage]


class FixityReportService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec) -> None:
        self._sessions = sessions
        self._cursors = cursors

    async def report(
        self,
        policy: AccessPolicy,
        *,
        since: datetime | None,
        outcome: str | None,
        limit: int,
        cursor: str | None,
    ) -> FixityReport:
        organization_id = policy.context.organization_id
        if organization_id is None:
            raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
        policy.require(Permission.FIXITY_READ)
        scope = query_scope(
            "fixity-reports",
            org=str(organization_id),
            since=None if since is None else since.isoformat(),
            outcome=outcome,
        )
        after = None
        if cursor is not None:
            try:
                marker, row_id = self._cursors.decode(cursor, scope=scope).after
                after = (datetime.fromisoformat(str(marker)), UUID(str(row_id)))
            except ValueError:
                raise KimokoError(ErrorCode.INVALID_CURSOR) from None
        window_start = clock.now() - timedelta(days=COVERAGE_DAYS)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            session = uow.session
            rows = await repository.read_many(
                session,
                organization_id,
                since=since,
                outcome=outcome,
                after=after,
                limit=limit + 1,
            )
            covered = await repository.coverage(session, organization_id, since=window_start)
            total = await repository.archive_file_count(session, organization_id)
        items, more = rows[:limit], len(rows) > limit
        next_cursor = None
        if more:
            last = items[-1]
            position = CursorPosition(scope, (last.checked_at.isoformat(), str(last.id)))
            next_cursor = self._cursors.encode(position)
        by_copy = {c.copy_location: c for c in covered}
        by_copy.setdefault(PRIMARY, CopyCoverage(PRIMARY, 0, 0, None))
        return FixityReport(items, next_cursor, total, sorted(by_copy.values(), key=_order))


def _order(copy: CopyCoverage) -> str:
    return copy.copy_location
