"""`GET /documents/{id}/timeline` (API_SPECIFICATION.md §8.2, E8.3; P8 on the private side).

A read: nothing is journalled. The document is read under `document.read` first (404 otherwise),
then its archived pages with the rights in the statement (INV-4). The cursor is bound to the
organisation, the caller, the document and the period (`INVALID_CURSOR` otherwise).
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import UnitOfWork
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.domain.timeline import (
    TimelinePosition,
    position_key,
    read_position,
    validate_period,
)
from kimoko.modules.documents.repositories import pages
from kimoko.modules.documents.services.common import member, read_document
from kimoko.modules.documents.services.pages import PageListing

__all__ = ["TimelineService"]

_ENDPOINT = "GET /documents/{id}/timeline"


class TimelineService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec) -> None:
        self._sessions = sessions
        self._cursors = cursors

    async def list(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        start: date | None,
        end: date | None,
        limit: int,
        cursor: str | None,
    ) -> PageListing:
        """`start` and `end` are `from` and `to`; `from > to` is `VALIDATION_ERROR`."""
        organization_id, user_id = member(policy)
        period = validate_period(start, end)
        scope = query_scope(
            _ENDPOINT, org=str(organization_id), user=str(user_id), document=str(document_id),
            start=None if start is None else start.isoformat(),
            end=None if end is None else end.isoformat(),
        )  # fmt: skip
        after = None
        if cursor is not None:
            after = read_position(self._cursors.decode(cursor, scope=scope).after)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            await read_document(uow, policy, document_id)
            rows = await pages.read_timeline(
                uow.session,
                policy,
                organization_id,
                document_id,
                period=period,
                after=after,
                limit=limit + 1,
            )
        items, next_cursor = rows[:limit], None
        if len(rows) > limit:
            last = items[-1]
            # An archived page always has its number (INV-2, `ck_page_number_iff_not_draft`).
            position = TimelinePosition(last.page_date_start, int(last.number or 0))
            next_cursor = self._cursors.encode(CursorPosition(scope, position_key(position)))
        return PageListing(items, next_cursor)
