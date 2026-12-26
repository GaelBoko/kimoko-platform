"""Reads of `app.publication` and `app.publication_page` outside the publisher, and the entries
of `app.publication_history` the module writes itself (DATABASE_DESIGN.md §12; E11.7a).

The publisher writes the publications (ADR 0072); the module only reads them to follow the
future pages of a publication (H-03). `publication_history` is append only (R17); its details
hold identifiers and counts, never content (DB-17). RLS isolates the organisations (INV-5); the
caller sets the clock (`core.clock`) and the ids come from `core.ids`.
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

__all__ = [
    "CHECK_FAILED",
    "FollowingPublication",
    "following_publications",
    "insert_history",
    "published_pages",
]

CHECK_FAILED: Final = "CHECK_FAILED"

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
    " VALUES (:id, :org, :request, :publication, :event, NULL, :at, CAST(:details AS jsonb))"
)


@dataclass(frozen=True, slots=True)
class FollowingPublication:
    request_id: UUID
    publication_id: UUID


async def following_publications(
    session: AsyncSession, organization_id: UUID, document_id: UUID
) -> list[FollowingPublication]:
    rows = await session.execute(_FOLLOWING, {"org": organization_id, "document": document_id})
    return [FollowingPublication(UUID(str(r)), UUID(str(p))) for r, p in rows]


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
) -> None:
    """A system entry (no `actor_id`)."""
    await session.execute(
        _INSERT_HISTORY,
        {
            "id": ids.new_id(),
            "org": organization_id,
            "request": request_id,
            "publication": publication_id,
            "event": event,
            "at": at,
            "details": json.dumps(dict(details), sort_keys=True, separators=(",", ":")),
        },
    )
