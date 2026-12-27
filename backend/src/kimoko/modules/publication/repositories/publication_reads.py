"""Reads of the publications for the members (API_SPECIFICATION.md §9.6; E12.1c1, ADR 0085).

The rights come from `documents` as a sub-select (`readable_document_ids`, the rule of
`document.read`, H-21) and stand in the `WHERE` of the statement, before sorting and paging
(INV-4): a publication of a document the caller does not read is never read, counted or paged.
RLS isolates the organisations (INV-5). The options of a publication are read on its request,
which the publisher copies onto the publication (`expires_at`, `download_terms`) and which alone
carries `include_future_pages`; `publication_request.updated_at` moves with every state change,
so it makes the version of the publication (ETag). Read only; the objects never leave the module.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy import (
    Boolean,
    DateTime,
    Integer,
    Select,
    String,
    Uuid,
    column,
    select,
    table,
    tuple_,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.publication.domain.publication_state import PublicationState

__all__ = [
    "HistoryEntry",
    "PublicationRow",
    "PublishedPageRow",
    "history_page",
    "list_publications",
    "published_page_rows",
    "read_publication_row",
]

_STATE: Final = ENUM(
    *(state.value for state in PublicationState),
    name="publication_state",
    schema="app",
    create_type=False,
)

_pub = table(
    "publication",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("request_id", Uuid),
    column("document_id", Uuid),
    column("public_slug", String),
    column("state", _STATE),
    column("published_at", DateTime(timezone=True)),
    column("ended_at", DateTime(timezone=True)),
    schema="app",
)
_req = table(
    "publication_request",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("public_title", String),
    column("license", String),
    column("download_terms", String),
    column("expires_at", DateTime(timezone=True)),
    column("include_future_pages", Boolean),
    column("updated_at", DateTime(timezone=True)),
    schema="app",
)
_page = table(
    "publication_page",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("publication_id", Uuid),
    column("source_page_id", Uuid),
    column("public_number", Integer),
    column("is_full_page", Boolean),
    column("published_at", DateTime(timezone=True)),
    column("withdrawn_at", DateTime(timezone=True)),
    schema="app",
)
_history = table(
    "publication_history",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("publication_id", Uuid),
    column("event", String),
    column("actor_id", Uuid),
    column("occurred_at", DateTime(timezone=True)),
    column("details", JSONB),
    schema="app",
)

_COLUMNS: Final = (
    _pub.c.id,
    _pub.c.request_id,
    _pub.c.document_id,
    _pub.c.public_slug,
    _pub.c.state,
    _pub.c.published_at,
    _pub.c.ended_at,
    _req.c.public_title,
    _req.c.license,
    _req.c.download_terms,
    _req.c.expires_at,
    _req.c.include_future_pages,
    _req.c.updated_at,
)


@dataclass(frozen=True, slots=True)
class PublicationRow:
    id: UUID
    request_id: UUID
    document_id: UUID
    public_slug: str
    state: PublicationState
    published_at: datetime
    ended_at: datetime | None
    public_title: str
    license: str | None
    download_terms: str
    expires_at: datetime | None
    include_future_pages: bool
    updated_at: datetime  # of the request: the version of the publication


@dataclass(frozen=True, slots=True)
class PublishedPageRow:
    page_id: UUID
    number: int
    is_full_page: bool
    published_at: datetime
    withdrawn_at: datetime | None


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    id: UUID
    event: str
    actor_id: UUID | None
    occurred_at: datetime
    details: Mapping[str, Any]  # JSON object of the entry: identifiers, counts, a reason


def _joined(organization_id: UUID, readable: Select[Any]) -> Select[Any]:
    return (
        select(*_COLUMNS)
        .select_from(
            _pub.join(
                _req,
                (_req.c.id == _pub.c.request_id)
                & (_req.c.organization_id == _pub.c.organization_id),
            )
        )
        .where(_pub.c.organization_id == organization_id, _pub.c.document_id.in_(readable))
    )


def _row(row: tuple[Any, ...]) -> PublicationRow:
    return PublicationRow(
        UUID(str(row[0])),
        UUID(str(row[1])),
        UUID(str(row[2])),
        row[3],
        PublicationState(row[4]),
        row[5],
        row[6],
        row[7],
        row[8],
        row[9],
        row[10],
        bool(row[11]),
        row[12],
    )


async def list_publications(
    session: AsyncSession,
    organization_id: UUID,
    readable: Select[Any],
    *,
    document_id: UUID | None,
    state: PublicationState | None,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[PublicationRow]:
    """The publications of the documents in `readable`, newest first."""
    query = _joined(organization_id, readable)
    if document_id is not None:
        query = query.where(_pub.c.document_id == document_id)
    if state is not None:
        query = query.where(_pub.c.state == state.value)
    if after is not None:
        query = query.where(tuple_(_pub.c.published_at, _pub.c.id) < tuple_(*after))
    query = query.order_by(_pub.c.published_at.desc(), _pub.c.id.desc()).limit(limit)
    return [_row(tuple(row)) for row in (await session.execute(query)).all()]


async def read_publication_row(
    session: AsyncSession, organization_id: UUID, readable: Select[Any], publication_id: UUID
) -> PublicationRow | None:
    """The publication when the caller reads its document, else None (`404`)."""
    query = _joined(organization_id, readable).where(_pub.c.id == publication_id)
    row = (await session.execute(query)).one_or_none()
    return None if row is None else _row(tuple(row))


async def published_page_rows(
    session: AsyncSession, organization_id: UUID, publication_id: UUID
) -> list[PublishedPageRow]:
    """The pages of the publication, by number (withdrawn ones too, with `withdrawn_at`)."""
    query = (
        select(
            _page.c.source_page_id,
            _page.c.public_number,
            _page.c.is_full_page,
            _page.c.published_at,
            _page.c.withdrawn_at,
        )
        .where(
            _page.c.organization_id == organization_id,
            _page.c.publication_id == publication_id,
        )
        .order_by(_page.c.public_number)
    )
    return [
        PublishedPageRow(UUID(str(r[0])), r[1], bool(r[2]), r[3], r[4])
        for r in (await session.execute(query)).all()
    ]


async def history_page(
    session: AsyncSession,
    organization_id: UUID,
    publication_id: UUID,
    *,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[HistoryEntry]:
    """The entries of the publication, oldest first (R17). The caller read the publication."""
    query = select(
        _history.c.id,
        _history.c.event,
        _history.c.actor_id,
        _history.c.occurred_at,
        _history.c.details,
    ).where(
        _history.c.organization_id == organization_id,
        _history.c.publication_id == publication_id,
    )
    if after is not None:
        query = query.where(tuple_(_history.c.occurred_at, _history.c.id) > tuple_(*after))
    query = query.order_by(_history.c.occurred_at, _history.c.id).limit(limit)
    return [
        HistoryEntry(
            UUID(str(r[0])),
            r[1],
            None if r[2] is None else UUID(str(r[2])),
            r[3],
            dict(r[4] or {}),
        )
        for r in (await session.execute(query)).all()
    ]
