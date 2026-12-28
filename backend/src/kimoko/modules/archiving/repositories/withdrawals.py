"""`page_withdrawal` (DATABASE_DESIGN.md §10; H-02; E12.4a), under the RLS of the organisation.

No content of the page is ever read here: a request names its page by identifier only.
"""

from __future__ import annotations

# ruff: noqa: S608 - constant SQL, every value is a bound parameter
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "STATE_FILTERS",
    "WithdrawalRow",
    "approve",
    "cancel",
    "execute",
    "executed_notices",
    "executed_of_page",
    "insert",
    "read",
    "read_many",
]

_COLUMNS: Final = (
    "id, page_id, reason_code::text, reason_text, public_notice, crypto_shred, requested_by,"
    " requested_at, approved_by_admin, approved_by_admin_at, approved_by_archivist,"
    " approved_by_archivist_at, executed_at, cancelled_at"
)
_NOTICES: Final = text(
    "SELECT page_id, public_notice FROM app.page_withdrawal WHERE organization_id = :org"
    " AND page_id = ANY(:pages) AND executed_at IS NOT NULL"
)
_OPEN: Final = "executed_at IS NULL AND cancelled_at IS NULL"
_BOTH: Final = "approved_by_admin IS NOT NULL AND approved_by_archivist IS NOT NULL"
# Fixed SQL per filter (never built from the caller's text).
STATE_FILTERS: Final = {
    "open": _OPEN,
    "awaiting_approvals": f"{_OPEN} AND NOT ({_BOTH})",
    "approved": f"{_OPEN} AND {_BOTH}",
    "executed": "executed_at IS NOT NULL",
    "cancelled": "cancelled_at IS NOT NULL",
}

_INSERT: Final = text(
    "INSERT INTO app.page_withdrawal (id, organization_id, page_id, reason_code, reason_text,"
    " public_notice, crypto_shred, requested_by, requested_at)"
    " VALUES (:id, :org, :page, CAST(:reason AS app.withdrawal_reason), :reason_text, :notice,"
    " :shred, :by, :at)"
)
_READ: Final = "SELECT " + _COLUMNS + " FROM app.page_withdrawal WHERE organization_id = :org"
_APPROVE: Final = {
    "org_admin": text(
        "UPDATE app.page_withdrawal SET approved_by_admin = :by, approved_by_admin_at = :at"
        " WHERE organization_id = :org AND id = :id"
    ),
    "archivist": text(
        "UPDATE app.page_withdrawal SET approved_by_archivist = :by,"
        " approved_by_archivist_at = :at WHERE organization_id = :org AND id = :id"
    ),
}
_EXECUTE: Final = text(
    "UPDATE app.page_withdrawal SET executed_at = :at WHERE organization_id = :org AND id = :id"
)
_CANCEL: Final = text(
    "UPDATE app.page_withdrawal SET cancelled_at = :at WHERE organization_id = :org AND id = :id"
)


@dataclass(frozen=True, slots=True)
class WithdrawalRow:
    id: UUID
    page_id: UUID
    reason_code: str
    reason_text: str
    public_notice: str
    crypto_shred: bool
    requested_by: UUID
    requested_at: datetime
    approved_by_admin: UUID | None
    approved_by_admin_at: datetime | None
    approved_by_archivist: UUID | None
    approved_by_archivist_at: datetime | None
    executed_at: datetime | None
    cancelled_at: datetime | None


async def insert(
    session: AsyncSession,
    *,
    id: UUID,
    organization_id: UUID,
    page_id: UUID,
    reason_code: str,
    reason_text: str,
    public_notice: str,
    crypto_shred: bool,
    requested_by: UUID,
    at: datetime,
) -> None:
    await session.execute(
        _INSERT,
        {
            "id": id,
            "org": organization_id,
            "page": page_id,
            "reason": reason_code,
            "reason_text": reason_text,
            "notice": public_notice,
            "shred": crypto_shred,
            "by": requested_by,
            "at": at,
        },
    )


async def read(
    session: AsyncSession, organization_id: UUID, withdrawal_id: UUID, *, lock: bool = False
) -> WithdrawalRow | None:
    sql = _READ + " AND id = :id" + (" FOR UPDATE" if lock else "")
    row = (
        await session.execute(text(sql), {"org": organization_id, "id": withdrawal_id})
    ).one_or_none()
    return None if row is None else WithdrawalRow(*row)


async def read_many(
    session: AsyncSession,
    organization_id: UUID,
    *,
    requested_by: UUID | None,
    state: str | None,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[WithdrawalRow]:
    """Newest first. `requested_by`: only that member's requests (INV-4, in the `WHERE`)."""
    sql = _READ
    params: dict[str, object] = {"org": organization_id, "limit": limit}
    if requested_by is not None:
        sql += " AND requested_by = :by"
        params["by"] = requested_by
    if state is not None:
        sql += " AND " + STATE_FILTERS[state]
    if after is not None:
        sql += " AND (requested_at, id) < (:after_at, :after_id)"
        params["after_at"], params["after_id"] = after
    sql += " ORDER BY requested_at DESC, id DESC LIMIT :limit"
    rows = await session.execute(text(sql), params)
    return [WithdrawalRow(*row) for row in rows]


async def approve(
    session: AsyncSession,
    organization_id: UUID,
    withdrawal_id: UUID,
    *,
    seat: str,
    user_id: UUID,
    at: datetime,
) -> None:
    params = {"org": organization_id, "id": withdrawal_id, "by": user_id, "at": at}
    await session.execute(_APPROVE[seat], params)


async def cancel(
    session: AsyncSession, organization_id: UUID, withdrawal_id: UUID, *, at: datetime
) -> None:
    await session.execute(_CANCEL, {"org": organization_id, "id": withdrawal_id, "at": at})


async def execute(
    session: AsyncSession, organization_id: UUID, withdrawal_id: UUID, *, at: datetime
) -> None:
    await session.execute(_EXECUTE, {"org": organization_id, "id": withdrawal_id, "at": at})


async def executed_notices(
    session: AsyncSession, organization_id: UUID, page_ids: list[UUID]
) -> dict[UUID, str]:
    """The public notice of each page among `page_ids` whose withdrawal is executed (a page is
    withdrawn once: `withdrawn` is terminal)."""
    if not page_ids:
        return {}
    rows = await session.execute(_NOTICES, {"org": organization_id, "pages": page_ids})
    return {row[0]: row[1] for row in rows}


async def executed_of_page(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> WithdrawalRow | None:
    """The executed withdrawal of a page (one at most: `withdrawn` is terminal), for its notice and
    its two approvers (quarantine, E12.4b3)."""
    sql = _READ + " AND page_id = :page AND executed_at IS NOT NULL"
    row = (
        await session.execute(text(sql), {"org": organization_id, "page": page_id})
    ).one_or_none()
    return None if row is None else WithdrawalRow(*row)
