"""Notifications of the caller (DATABASE_DESIGN.md §13.5; E2.6). Written by `core.notifications`.

Every query names the recipient explicitly, on top of the RLS (`tenant_isolation` and the
restrictive `notification_recipient`): the list is filtered before sorting and paging (INV-4).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CursorResult, text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class NotificationRecord:
    id: UUID
    kind: str
    object_type: str
    object_id: UUID
    params: dict[str, Any]  # JSON object: identifiers and i18n parameters
    created_at: datetime
    read_at: datetime | None


_LIST = text(
    "SELECT id, kind, object_type, object_id, params, created_at, read_at"
    " FROM app.notification"
    " WHERE organization_id = :org AND user_id = :user"
    "   AND (NOT :unread OR read_at IS NULL)"
    "   AND (CAST(:after_at AS timestamptz) IS NULL"
    "        OR (created_at, id) < (CAST(:after_at AS timestamptz), :after_id))"
    " ORDER BY created_at DESC, id DESC"
    " LIMIT :limit"
)
# Marks read once; an already read notification keeps its first `read_at`.
_MARK_READ = text(
    "UPDATE app.notification SET read_at = :now"
    " WHERE id = :id AND organization_id = :org AND user_id = :user AND read_at IS NULL"
)
_EXISTS = text(
    "SELECT 1 FROM app.notification WHERE id = :id AND organization_id = :org AND user_id = :user"
)
# Without a user in the transaction (worker), the restrictive policy shows the organisation's.
_DELIVERY = text(
    "SELECT user_id, kind FROM app.notification WHERE id = :id AND organization_id = :org"
)
_DELETE_EXPIRED = text(
    "DELETE FROM app.notification"
    " WHERE organization_id = :org AND read_at IS NOT NULL AND read_at < :cutoff"
)


async def own(
    session: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
    *,
    unread: bool,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[NotificationRecord]:
    params = {
        "org": organization_id,
        "user": user_id,
        "unread": unread,
        "after_at": after[0] if after else None,
        "after_id": after[1] if after else None,
        "limit": limit,
    }
    rows = (await session.execute(_LIST, params)).all()
    return [
        NotificationRecord(
            id=row.id,
            kind=row.kind,
            object_type=row.object_type,
            object_id=row.object_id,
            params=dict(row.params),
            created_at=row.created_at,
            read_at=row.read_at,
        )
        for row in rows
    ]


async def mark_read(
    session: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
    notification_id: UUID,
    now: datetime,
) -> bool:
    """`True` when the caller's notification exists (read now or already read)."""
    key = {"id": notification_id, "org": organization_id, "user": user_id}
    await session.execute(_MARK_READ, {**key, "now": now})
    return (await session.execute(_EXISTS, key)).first() is not None


@dataclass(frozen=True, slots=True)
class Delivery:
    recipient: UUID
    kind: str


async def delivery(
    session: AsyncSession, organization_id: UUID, notification_id: UUID
) -> Delivery | None:
    row = (
        await session.execute(_DELIVERY, {"id": notification_id, "org": organization_id})
    ).one_or_none()
    return None if row is None else Delivery(recipient=row.user_id, kind=row.kind)


async def delete_expired(session: AsyncSession, organization_id: UUID, cutoff: datetime) -> int:
    """Delete the organisation's notifications read before `cutoff`; returns how many."""
    result = await session.execute(_DELETE_EXPIRED, {"org": organization_id, "cutoff": cutoff})
    assert isinstance(result, CursorResult)  # a DELETE
    return result.rowcount
