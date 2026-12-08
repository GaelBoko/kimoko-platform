"""`app.source` and `app.block_source` (DATABASE_DESIGN.md §9). The only code that knows them.

`provenance` knows nothing of documents: what a caller may see is a condition it receives,
`visible_blocks` (a SELECT of block ids built by `documents` with the rights). A source is visible
to its creator and through a visible block, in the same statement (INV-4, H-34).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    ColumnElement,
    DateTime,
    Select,
    String,
    Uuid,
    and_,
    column,
    or_,
    select,
    table,
    text,
)
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.provenance.domain.sources import NewSource

__all__ = [
    "LinkedSource",
    "SourceRecord",
    "confirm_type",
    "insert",
    "link",
    "linked_count",
    "of_blocks",
    "search",
    "unlink",
]

_source = table(
    "source",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("source_type_code", String),
    column("type_confirmed_by", Uuid),
    column("reference_text", String),
    column("url", String),
    column("csl_json"),
    column("archived_page_id", Uuid),
    column("author_identified", Boolean),
    column("date_known", Boolean),
    column("created_by", Uuid),
    column("created_at", DateTime(timezone=True)),
    schema="app",
)
_block_source = table(
    "block_source",
    column("block_id", Uuid),
    column("source_id", Uuid),
    column("organization_id", Uuid),
    column("locator", String),
    schema="app",
)


@dataclass(frozen=True, slots=True)
class SourceRecord:
    id: UUID
    source_type: str
    type_confirmed: bool
    reference_text: str
    url: str | None
    csl_json: dict[str, Any] | None
    archived_page_id: UUID | None
    author_identified: bool | None
    date_known: bool | None
    created_by: UUID
    created_at: datetime


@dataclass(frozen=True, slots=True)
class LinkedSource:
    block_id: UUID
    locator: str | None
    source: SourceRecord


_COLUMNS = (
    _source.c.id,
    _source.c.source_type_code,
    _source.c.type_confirmed_by.is_not(None),
    _source.c.reference_text,
    _source.c.url,
    _source.c.csl_json,
    _source.c.archived_page_id,
    _source.c.author_identified,
    _source.c.date_known,
    _source.c.created_by,
    _source.c.created_at,
)


def _visible(
    organization_id: UUID, user_id: UUID, visible_blocks: Select[Any]
) -> ColumnElement[bool]:
    through_a_block = select(_block_source.c.source_id).where(
        _block_source.c.block_id.in_(visible_blocks)
    )
    return and_(
        _source.c.organization_id == organization_id,
        or_(_source.c.created_by == user_id, _source.c.id.in_(through_a_block)),
    )


async def insert(
    session: AsyncSession,
    *,
    source_id: UUID,
    organization_id: UUID,
    created_by: UUID,
    source: NewSource,
) -> None:
    await session.execute(
        text(
            "INSERT INTO app.source (id, organization_id, source_type_code, reference_text, url,"
            " csl_json, archived_page_id, author_identified, date_known, created_by) VALUES (:id,"
            " :org, :type, :reference, :url, CAST(:csl AS jsonb), :page, :author, :date, :by)"
        ),
        {
            "id": source_id,
            "org": organization_id,
            "type": source.source_type,
            "reference": source.reference_text,
            "url": source.url,
            "csl": None if source.csl_json is None else json.dumps(source.csl_json),
            "page": source.archived_page_id,
            "author": source.author_identified,
            "date": source.date_known,
            "by": created_by,
        },
    )


async def search(
    session: AsyncSession,
    organization_id: UUID,
    user_id: UUID,
    visible_blocks: Select[Any],
    *,
    source_id: UUID | None = None,
    contains: str | None = None,
    source_type: str | None = None,
    after: tuple[datetime, UUID] | None = None,
    limit: int,
) -> list[SourceRecord]:
    """Newest first. `source_id` reads one visible source."""
    query = select(*_COLUMNS).where(_visible(organization_id, user_id, visible_blocks))
    if source_id is not None:
        query = query.where(_source.c.id == source_id)
    if source_type is not None:
        query = query.where(_source.c.source_type_code == source_type)
    if contains:
        escaped = contains.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(_source.c.reference_text.ilike(f"%{escaped}%", escape="\\"))
    if after is not None:
        query = query.where(
            or_(
                _source.c.created_at < after[0],
                and_(_source.c.created_at == after[0], _source.c.id < after[1]),
            )
        )
    query = query.order_by(_source.c.created_at.desc(), _source.c.id.desc()).limit(limit)
    return [SourceRecord(*row) for row in (await session.execute(query)).all()]


async def of_blocks(
    session: AsyncSession, organization_id: UUID, block_ids: Sequence[UUID]
) -> list[LinkedSource]:
    """The sources of blocks the caller may see (checked by the caller)."""
    if not block_ids:
        return []
    query = (
        select(_block_source.c.block_id, _block_source.c.locator, *_COLUMNS)
        .select_from(_block_source.join(_source, _source.c.id == _block_source.c.source_id))
        .where(
            _block_source.c.organization_id == organization_id,
            _block_source.c.block_id.in_(list(block_ids)),
        )
        .order_by(_source.c.created_at, _source.c.id)
    )
    rows = (await session.execute(query)).all()
    return [LinkedSource(row[0], row[1], SourceRecord(*row[2:])) for row in rows]


async def linked_count(session: AsyncSession, organization_id: UUID, block_id: UUID) -> int:
    found = await session.execute(
        text(
            "SELECT count(*) FROM app.block_source WHERE organization_id = :org AND block_id = :b"
        ),
        {"org": organization_id, "b": block_id},
    )
    return int(found.scalar_one())


async def link(
    session: AsyncSession,
    organization_id: UUID,
    block_id: UUID,
    source_id: UUID,
    locator: str | None,
) -> bool:
    """False if the block already cites the source."""
    inserted = await session.execute(
        text(
            "INSERT INTO app.block_source (block_id, source_id, organization_id, locator)"
            " VALUES (:b, :s, :org, :locator) ON CONFLICT (block_id, source_id) DO NOTHING"
            " RETURNING 1"
        ),
        {"b": block_id, "s": source_id, "org": organization_id, "locator": locator},
    )
    return inserted.first() is not None


async def unlink(
    session: AsyncSession, organization_id: UUID, block_id: UUID, source_id: UUID
) -> bool:
    deleted = await session.execute(
        text(
            "DELETE FROM app.block_source WHERE organization_id = :org AND block_id = :b"
            " AND source_id = :s RETURNING 1"
        ),
        {"org": organization_id, "b": block_id, "s": source_id},
    )
    return deleted.first() is not None


async def confirm_type(
    session: AsyncSession,
    organization_id: UUID,
    source_id: UUID,
    *,
    source_type: str,
    confirmed_by: UUID,
    confirmed_at: datetime,
) -> None:
    await session.execute(
        text(
            "UPDATE app.source SET source_type_code = :type, type_confirmed_by = :by,"
            " type_confirmed_at = :at WHERE organization_id = :org AND id = :id"
        ),
        {
            "type": source_type,
            "by": confirmed_by,
            "at": confirmed_at,
            "org": organization_id,
            "id": source_id,
        },
    )
