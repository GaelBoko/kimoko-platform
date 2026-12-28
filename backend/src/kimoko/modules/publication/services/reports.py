"""The administrator handles the reports of the visitors (DOMAIN_MODEL.md §9.16, H-12, SEC-16;
E12.2b, ADR 0086).

- `list`: the queue of the organisation, open or handled, oldest first, paged by cursor.
  `publication.report.handle` (the administrator) is applied in the statement (INV-4): anyone
  else gets an empty list. The contact of the visitor is never read.
- `resolve`: in one transaction, the report locked, handled once (`REPORT_ALREADY_HANDLED`
  otherwise), its contact erased (SEC-16), the journal written (`PUBLICATION_REPORT_HANDLED`:
  identifiers, the action, the reason category and the length of the resolution; never the
  message, the contact nor the resolution, INV-6), and, for `suspend` or `withdraw`, the
  publication moved with the resolution as its reason (`lifecycle.moderate`: same rights,
  history, journal and event as `POST /publications/{id}/suspend|withdraw`). A move that cannot
  happen (`409 PUBLICATION_INVALID_TRANSITION`) leaves the report open.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.idempotency import CommitHook
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.publication.domain.publication_state import PublicationState
from kimoko.modules.publication.domain.reports import (
    ReportAction,
    ReportState,
    ReportTarget,
    require_resolution,
)
from kimoko.modules.publication.repositories import report_queue
from kimoko.modules.publication.repositories.report_queue import ReportRow
from kimoko.modules.publication.services.lifecycle import moderate

__all__ = ["PublicationReportService", "ReportPage", "ReportResolved"]


@dataclass(frozen=True, slots=True)
class ReportPage:
    items: Sequence[ReportRow]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class ReportResolved:
    id: UUID
    publication_id: UUID
    action: ReportAction
    handled_by: UUID
    handled_at: datetime
    publication_state: PublicationState | None  # after the action; None for `none`


class PublicationReportService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec) -> None:
        self._sessions = sessions
        self._cursors = cursors

    async def list(
        self, policy: AccessPolicy, *, state: ReportState, limit: int, cursor: str | None
    ) -> ReportPage:
        organization_id, user_id = _member(policy, missing=ErrorCode.ORGANIZATION_REQUIRED)
        scope = query_scope(
            "publication-reports", org=str(organization_id), user=str(user_id), state=state.value
        )
        after = self._after(cursor, scope)

        def restrict(query: Select[tuple[object, ...]]) -> Select[tuple[object, ...]]:
            return policy.filter_query(Permission.PUBLICATION_REPORT_HANDLE, query)

        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            rows = await report_queue.list_reports(
                uow.session, organization_id, restrict, state=state, after=after, limit=limit + 1
            )
        items = rows[:limit]
        next_cursor = None
        if len(rows) > limit:
            last = items[-1]
            position = CursorPosition(scope, (last.created_at.isoformat(), str(last.id)))
            next_cursor = self._cursors.encode(position)
        return ReportPage(items, next_cursor)

    async def resolve(
        self,
        policy: AccessPolicy,
        report_id: UUID,
        resolution: str,
        action: ReportAction,
        *,
        on_commit: CommitHook[ReportResolved] | None = None,
    ) -> ReportResolved:
        organization_id, user_id = _member(policy, missing=None)
        # Before any read: a member who may not handle reports learns nothing (`404`).
        policy.require(Permission.PUBLICATION_REPORT_HANDLE, ReportTarget(organization_id))
        text = require_resolution(resolution)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            report = await report_queue.read_report(
                uow.session, organization_id, report_id, lock=True
            )
            if report is None:
                raise NotFoundError()
            if report.handled_at is not None:
                raise KimokoError(ErrorCode.REPORT_ALREADY_HANDLED)
            moved_to: PublicationState | None = None
            target = action.target
            if target is not None:
                moved = await moderate(uow, policy, report.publication_id, target, text)
                moved_to = moved.state
            now = clock.now()
            await report_queue.mark_handled(
                uow.session,
                organization_id,
                report.id,
                handled_by=user_id,
                handled_at=now,
                resolution=text,
            )
            await AuditLog().append(
                uow,
                AuditActor.of(policy.context),
                AuditOperation.PUBLICATION_REPORT_HANDLED,
                "publication_report",
                report.id,
                {
                    "publication_id": str(report.publication_id),
                    "reason": report.reason,  # the category chosen by the visitor
                    "action": action.value,
                    "resolution_length": len(text),
                },
            )
            resolved = ReportResolved(
                report.id, report.publication_id, action, user_id, now, moved_to
            )
            if on_commit is not None:
                await on_commit(uow, resolved)
        return resolved

    def _after(self, cursor: str | None, scope: str) -> tuple[datetime, UUID] | None:
        if cursor is None:
            return None
        try:
            marker, row_id = self._cursors.decode(cursor, scope=scope).after
            return datetime.fromisoformat(str(marker)), UUID(str(row_id))
        except ValueError:
            raise KimokoError(ErrorCode.INVALID_CURSOR) from None


def _member(policy: AccessPolicy, *, missing: ErrorCode | None) -> tuple[UUID, UUID]:
    """An organisation context and a member; otherwise `missing`, or `404`."""
    organization_id = policy.context.organization_id
    user_id = policy.context.user_id
    if organization_id is None or user_id is None:
        if missing is not None:
            raise KimokoError(missing)
        raise NotFoundError()
    return organization_id, user_id
