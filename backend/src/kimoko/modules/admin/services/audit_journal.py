"""Journal of the active organisation (`GET /audit`, E13.1a; SECURITY_MODEL.md §11, API §8.11).

`audit.read` on the organisation's chain is checked first, then the same permission restricts the
SQL query itself, before the sort and the limit (INV-4); RLS closes the other organisations
(INV-5). Entries leave as stored: identifiers, codes and states (`core.audit.check_details`),
never a content nor a name. No total is given. Reading writes nothing, not even in the journal.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditFilters, JournalEntry, entries_query, read_entries
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.admin.domain.chains import AuditChain

__all__ = ["AuditJournalService", "JournalPage"]


@dataclass(frozen=True, slots=True)
class JournalPage:
    items: list[JournalEntry]
    next_cursor: str | None


class AuditJournalService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec) -> None:
        self._sessions = sessions
        self._cursors = cursors

    async def list(
        self, policy: AccessPolicy, filters: AuditFilters, *, limit: int, cursor: str | None
    ) -> JournalPage:
        organization_id = policy.context.organization_id
        if organization_id is None:
            raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
        policy.require(Permission.AUDIT_READ, AuditChain(organization_id))
        scope = query_scope(
            "audit",
            org=str(organization_id),
            object_type=filters.object_type,
            object_id=None if filters.object_id is None else str(filters.object_id),
            operation=filters.operation,
            actor_id=None if filters.actor_id is None else str(filters.actor_id),
            since=None if filters.since is None else filters.since.isoformat(),
            until=None if filters.until is None else filters.until.isoformat(),
        )
        query = policy.filter_query(
            Permission.AUDIT_READ,
            entries_query(
                organization_id, filters, before=self._before(cursor, scope), limit=limit + 1
            ),
        )
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            rows = await read_entries(uow.session, query)
        items = rows[:limit]
        next_cursor = None
        if len(rows) > limit:
            next_cursor = self._cursors.encode(CursorPosition(scope, (items[-1].record.seq,)))
        return JournalPage(items, next_cursor)

    def _before(self, cursor: str | None, scope: str) -> int | None:
        if cursor is None:
            return None
        after = self._cursors.decode(cursor, scope=scope).after
        if len(after) != 1 or not isinstance(after[0], int):
            raise KimokoError(ErrorCode.INVALID_CURSOR)
        return after[0]
