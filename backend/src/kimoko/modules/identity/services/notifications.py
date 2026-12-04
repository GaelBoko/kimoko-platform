"""The caller's notifications in the active organisation (API_SPECIFICATION.md §8.1; DB-20, E2.6).

- `list` (`GET /notifications?unread=true`): the caller's own notifications only, newest first,
  by cursor (bound to the organisation, the user and the filter). No permission of the matrix:
  being a member of the active organisation (`organization_context`) is enough, and a member
  only ever reads what is addressed to them (SQL filter + restrictive RLS).
- `mark_read` (`POST /notifications/{id}/read`): `204`; already read keeps its first date;
  unknown, someone else's or another organisation's: `404` (INV-5).
- `NotificationCleanup` (`identity.cleanup_notifications`, daily): one transaction per
  organisation, deletes those read more than 180 days ago (DATABASE_DESIGN.md §13.6; the trigger
  `trg_notification_purge_only` refuses any other).

Neither reading nor purging is a business operation of the catalogue (DOMAIN_MODEL.md §12): no
journal entry. The operation that produced a notification is journalled by its producer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.identity.repositories import notifications
from kimoko.modules.identity.repositories.notifications import NotificationRecord
from kimoko.modules.identity.services.directory import OrganizationDirectory

RETENTION: Final = timedelta(days=180)
_ENDPOINT: Final = "GET /notifications"

_log = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class NotificationPage:
    items: list[NotificationRecord]
    next_cursor: str | None


class NotificationService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec) -> None:
        self._sessions = sessions
        self._cursors = cursors

    async def list(
        self, policy: AccessPolicy, *, unread: bool, limit: int, cursor: str | None
    ) -> NotificationPage:
        organization_id, user_id = _recipient(policy)
        scope = query_scope(_ENDPOINT, org=str(organization_id), user=str(user_id), unread=unread)
        after = None if cursor is None else _position(self._cursors.decode(cursor, scope=scope))
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            rows = await notifications.own(
                uow.session, organization_id, user_id, unread=unread, after=after, limit=limit + 1
            )
        items, more = rows[:limit], len(rows) > limit
        next_cursor = None
        if more:
            last = items[-1]
            position = CursorPosition(scope, (last.created_at.isoformat(), str(last.id)))
            next_cursor = self._cursors.encode(position)
        return NotificationPage(items=items, next_cursor=next_cursor)

    async def mark_read(self, policy: AccessPolicy, notification_id: UUID) -> None:
        organization_id, user_id = _recipient(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            found = await notifications.mark_read(
                uow.session, organization_id, user_id, notification_id, clock.now()
            )
        if not found:
            raise NotFoundError()


class NotificationCleanup:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def run(self) -> int:
        """Delete, in every organisation, the notifications read over 180 days ago."""
        cutoff = clock.now() - RETENTION
        total = 0
        for organization in await OrganizationDirectory(self._sessions).all():
            scope = DbScope.for_organization(organization.id)
            async with UnitOfWork(self._sessions, scope) as uow:
                deleted = await notifications.delete_expired(uow.session, organization.id, cutoff)
            if deleted:
                _log.info(
                    "notifications_purged", organization_id=str(organization.id), deleted=deleted
                )
            total += deleted
        return total


def _recipient(policy: AccessPolicy) -> tuple[UUID, UUID]:
    context = policy.context
    # `access_policy` only builds organisation contexts of an authenticated member.
    assert context.organization_id is not None
    assert context.user_id is not None
    return context.organization_id, context.user_id


def _position(position: CursorPosition) -> tuple[datetime, UUID]:
    try:
        created_at, notification_id = position.after
        if not isinstance(created_at, str) or not isinstance(notification_id, str):
            raise ValueError
        return datetime.fromisoformat(created_at), UUID(notification_id)
    except ValueError:
        raise KimokoError(ErrorCode.INVALID_CURSOR) from None
