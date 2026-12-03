"""Members of the active organisation (API_SPECIFICATION.md §8.1, E1.5d).

`org.members.manage` (`org_admin`, with its second factor, SEC-01) is required before anything
is read; the organisation of the path must be the active one, otherwise `404` (INV-5, API-02).
The list is read under the RLS of the organisation and paginated by signed cursor (§6).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.identity.repositories import memberships
from kimoko.modules.identity.repositories.memberships import MemberRecord

_ENDPOINT: Final = "GET /organizations/{org_id}/members"


@dataclass(frozen=True, slots=True)
class MemberPage:
    items: list[MemberRecord]
    next_cursor: str | None


class MemberService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], cursors: CursorCodec) -> None:
        self._sessions = sessions
        self._cursors = cursors

    async def list(
        self, policy: AccessPolicy, organization_id: UUID, *, limit: int, cursor: str | None
    ) -> MemberPage:
        context = policy.context
        if context.organization_id != organization_id:
            raise NotFoundError()
        policy.require(Permission.ORG_MEMBERS_MANAGE)
        # The cursor is bound to this organisation: replayed elsewhere it is invalid.
        scope = query_scope(_ENDPOINT, org=str(organization_id))
        after = None if cursor is None else _position(self._cursors.decode(cursor, scope=scope))
        async with UnitOfWork(self._sessions, context.db_scope()) as uow:
            rows = await memberships.members(
                uow.session, organization_id, after=after, limit=limit + 1
            )
        items, more = rows[:limit], len(rows) > limit
        next_cursor = None
        if more:
            last = items[-1]
            position = CursorPosition(scope, (last.joined_at.isoformat(), str(last.user_id)))
            next_cursor = self._cursors.encode(position)
        return MemberPage(items=items, next_cursor=next_cursor)


def _position(position: CursorPosition) -> tuple[datetime, UUID]:
    try:
        joined_at, user_id = position.after
        if not isinstance(joined_at, str) or not isinstance(user_id, str):
            raise ValueError
        return datetime.fromisoformat(joined_at), UUID(user_id)
    except ValueError:
        raise KimokoError(ErrorCode.INVALID_CURSOR) from None
