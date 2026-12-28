"""Reads of `app.publication` and `app.publication_page` outside the publisher, and the entries
of `app.publication_history` the module writes itself (DATABASE_DESIGN.md §12; E11.7a).

The publisher writes the publications (ADR 0072); the module reads them to follow the future
pages of a publication (H-03) and moves their state (E12.1: withdrawal, expiry, suspension,
resumption; `state` and `ended_at`) and its options (E12.1c2: `expires_at` and `download_terms`,
the other columns `app_rw` may update).
`publication_history` is append only (R17); its details hold identifiers and counts, and the
reason a member gave for a withdrawal or a suspension (ADR 0083, ADR 0084), never documentary
content. RLS isolates the organisations (INV-5); the caller sets the clock (`core.clock`) and
the ids come from `core.ids`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import ids
from kimoko.core.hashing import JsonValue
from kimoko.modules.publication.domain.publication_state import PublicationState

__all__ = [
    "CHECK_FAILED",
    "CHECK_OVERRIDDEN",
    "EXPIRED",
    "REPORTED",
    "RESUMED",
    "SUSPENDED",
    "UPDATED",
    "WITHDRAWN",
    "FollowingPublication",
    "PublicationRecord",
    "due_for_expiry",
    "following_publications",
    "insert_history",
    "move_publication",
    "online_publication",
    "publication_of_request",
    "published_pages",
    "read_publication",
    "set_options",
]

CHECK_FAILED: Final = "CHECK_FAILED"
CHECK_OVERRIDDEN: Final = "CHECK_OVERRIDDEN"
WITHDRAWN: Final = "WITHDRAWN"
EXPIRED: Final = "EXPIRED"
SUSPENDED: Final = "SUSPENDED"
RESUMED: Final = "RESUMED"
REPORTED: Final = "REPORTED"  # a visitor's report filed (E12.2a, ADR 0086)
UPDATED: Final = "UPDATED"
_READ_SQL: Final = (
    "SELECT id, request_id, document_id, state, expires_at, ended_at FROM app.publication"
    " WHERE organization_id = :org AND id = :id"
)
_READ: Final = text(_READ_SQL)
_READ_LOCKED: Final = text(_READ_SQL + " FOR UPDATE")
_MOVE: Final = text(
    "UPDATE app.publication SET state = CAST(:state AS app.publication_state), ended_at = :at"
    " WHERE organization_id = :org AND id = :id"
)
_SET_OPTIONS: Final = text(
    "UPDATE app.publication SET expires_at = :expires, download_terms = :terms"
    " WHERE organization_id = :org AND id = :id"
)
# `ix_publication_expiry`. Not locked: each one is locked and checked again by the service.
_DUE: Final = text(
    "SELECT id FROM app.publication WHERE organization_id = :org AND state = 'published'"
    " AND expires_at <= :now ORDER BY expires_at, id"
)
_ONLINE: Final = text(
    "SELECT id FROM app.publication WHERE organization_id = :org AND request_id = :request"
    " AND state = 'published'"
)
_OF_REQUEST: Final = text(
    "SELECT id FROM app.publication WHERE organization_id = :org AND request_id = :request"
)

# A request still `published`, whose publication is online, that takes the future pages (R15).
_FOLLOWING: Final = text(
    "SELECT r.id, p.id FROM app.publication_request r"
    " JOIN app.publication p ON p.organization_id = r.organization_id AND p.request_id = r.id"
    " WHERE r.organization_id = :org AND r.document_id = :document"
    " AND r.state = 'published' AND p.state = 'published' AND r.include_future_pages"
    " ORDER BY r.id"
)
_PUBLISHED_PAGES: Final = text(
    "SELECT source_page_id FROM app.publication_page"
    " WHERE organization_id = :org AND publication_id = :publication"
)
_INSERT_HISTORY: Final = text(
    "INSERT INTO app.publication_history (id, organization_id, request_id, publication_id,"
    " event, actor_id, occurred_at, details)"
    " VALUES (:id, :org, :request, :publication, :event, :actor, :at, CAST(:details AS jsonb))"
)


@dataclass(frozen=True, slots=True)
class PublicationRecord:
    id: UUID
    request_id: UUID
    document_id: UUID
    state: PublicationState
    expires_at: datetime | None
    ended_at: datetime | None


async def read_publication(
    session: AsyncSession, organization_id: UUID, publication_id: UUID, *, lock: bool = False
) -> PublicationRecord | None:
    params = {"org": organization_id, "id": publication_id}
    row = (await session.execute(_READ_LOCKED if lock else _READ, params)).one_or_none()
    if row is None:
        return None
    return PublicationRecord(
        UUID(str(row[0])),
        UUID(str(row[1])),
        UUID(str(row[2])),
        PublicationState(row[3]),
        row[4],
        row[5],
    )


async def move_publication(
    session: AsyncSession,
    organization_id: UUID,
    publication_id: UUID,
    state: PublicationState,
    *,
    ended_at: datetime | None,
) -> None:
    """The new state; `ended_at` set for `withdrawn` and `expired`, null otherwise
    (`ck_publication_ended`)."""
    params = {"org": organization_id, "id": publication_id, "state": state.value, "at": ended_at}
    await session.execute(_MOVE, params)


async def set_options(
    session: AsyncSession,
    organization_id: UUID,
    publication_id: UUID,
    *,
    expires_at: datetime | None,
    download_terms: str,
) -> None:
    """The options the publication copies from its request, changed with it (E12.1c2): a copy
    made again (`publisher rebuild`, resumption) compares them with the request's."""
    params = {
        "org": organization_id,
        "id": publication_id,
        "expires": expires_at,
        "terms": download_terms,
    }
    await session.execute(_SET_OPTIONS, params)


async def due_for_expiry(session: AsyncSession, organization_id: UUID, now: datetime) -> list[UUID]:
    """The `published` publications whose `expires_at` has passed."""
    rows = await session.execute(_DUE, {"org": organization_id, "now": now})
    return [UUID(str(row[0])) for row in rows]


@dataclass(frozen=True, slots=True)
class FollowingPublication:
    request_id: UUID
    publication_id: UUID


async def following_publications(
    session: AsyncSession, organization_id: UUID, document_id: UUID
) -> list[FollowingPublication]:
    rows = await session.execute(_FOLLOWING, {"org": organization_id, "document": document_id})
    return [FollowingPublication(UUID(str(r)), UUID(str(p))) for r, p in rows]


async def online_publication(
    session: AsyncSession, organization_id: UUID, request_id: UUID
) -> UUID | None:
    """The publication of the request when it is online (`published`), else None (E11.7c)."""
    params = {"org": organization_id, "request": request_id}
    found = (await session.execute(_ONLINE, params)).scalar_one_or_none()
    return None if found is None else UUID(str(found))


async def publication_of_request(
    session: AsyncSession, organization_id: UUID, request_id: UUID
) -> UUID | None:
    """The publication of the request, in any state (`request_id` is unique)."""
    params = {"org": organization_id, "request": request_id}
    found = (await session.execute(_OF_REQUEST, params)).scalar_one_or_none()
    return None if found is None else UUID(str(found))


async def published_pages(
    session: AsyncSession, organization_id: UUID, publication_id: UUID
) -> set[UUID]:
    """The private pages the publication holds (withdrawn ones included: never added again)."""
    rows = await session.execute(
        _PUBLISHED_PAGES, {"org": organization_id, "publication": publication_id}
    )
    return {UUID(str(row[0])) for row in rows}


async def insert_history(
    session: AsyncSession,
    *,
    organization_id: UUID,
    request_id: UUID,
    publication_id: UUID,
    event: str,
    at: datetime,
    details: Mapping[str, JsonValue],
    actor_id: UUID | None = None,
) -> None:
    """An entry of the history; `actor_id` None for the system, else the member who decided."""
    await session.execute(
        _INSERT_HISTORY,
        {
            "id": ids.new_id(),
            "org": organization_id,
            "request": request_id,
            "publication": publication_id,
            "event": event,
            "actor": actor_id,
            "at": at,
            "details": json.dumps(dict(details), sort_keys=True, separators=(",", ":")),
        },
    )
