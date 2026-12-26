"""OAI-PMH records from `pub.oai_record` (API_SPECIFICATION.md §11; E11.5, ADR 0077).

The record is the only source of the metadata (DB-26). Its status is read with its publication:
a record whose publication is suspended, expired or gone is served as deleted, without
metadata, though `pub.oai_record` only marks it at a withdrawal (E12.1 will write the other ends).
Its datestamp is then the latest of the record's, the expiry passed and the publication's last
change, so an incremental harvest sees it go. Static SQL, every value a parameter.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.public_api.oai_protocol import OaiRecord, OaiSet

__all__ = ["ListFilters", "earliest_datestamp", "list_records", "list_sets", "read_record"]

_EFFECTIVE: Final = (
    "WITH effective AS ("
    " SELECT r.identifier, r.set_spec,"
    " (NOT r.is_deleted AND p.id IS NOT NULL AND p.is_active"
    " AND (p.expires_at IS NULL OR p.expires_at > :now)) AS live,"
    " r.datestamp, r.is_deleted, r.metadata_dc,"
    " CASE WHEN r.is_deleted OR p.id IS NULL THEN r.datestamp"
    " ELSE greatest(r.datestamp,"
    " CASE WHEN p.expires_at <= :now THEN p.expires_at END,"
    " CASE WHEN NOT p.is_active THEN p.updated_at END) END AS end_datestamp"
    " FROM pub.oai_record r LEFT JOIN pub.publication p ON p.id = r.publication_id),"
    " shown AS (SELECT identifier, set_spec,"
    " CASE WHEN live THEN datestamp ELSE end_datestamp END AS effective_datestamp,"
    " live, CASE WHEN live THEN metadata_dc END AS metadata FROM effective)"
    " SELECT identifier, set_spec, effective_datestamp, live, metadata FROM shown"
)
_ONE: Final = text(_EFFECTIVE + " WHERE identifier = :identifier")
_LIST: Final = text(
    _EFFECTIVE + " WHERE (CAST(:set_spec AS text) IS NULL OR set_spec = :set_spec)"
    " AND (CAST(:date_from AS timestamptz) IS NULL OR effective_datestamp >= :date_from)"
    " AND (CAST(:date_until AS timestamptz) IS NULL OR effective_datestamp < :date_until)"
    " AND (CAST(:after AS text) IS NULL OR identifier > :after)"
    " ORDER BY identifier LIMIT :limit"
)
_SETS: Final = text(
    "SELECT o.slug, o.name FROM pub.organization o"
    " WHERE EXISTS (SELECT 1 FROM pub.oai_record r WHERE r.set_spec = o.slug) ORDER BY o.slug"
)
# Every effective datestamp is at least the record's own: its minimum is a true lower bound.
_EARLIEST: Final = text("SELECT min(datestamp) FROM pub.oai_record")


@dataclass(frozen=True, slots=True)
class ListFilters:
    set_spec: str | None = None
    date_from: datetime | None = None  # inclusive
    date_until: datetime | None = None  # exclusive


def _record(row: tuple[object, ...]) -> OaiRecord:
    identifier, set_spec, datestamp, live, metadata = row
    assert isinstance(identifier, str)
    assert isinstance(set_spec, str)
    assert isinstance(datestamp, datetime)
    return OaiRecord(
        identifier=identifier,
        set_spec=set_spec,
        datestamp=datestamp,
        deleted=not live,
        metadata=metadata if isinstance(metadata, dict) else None,
    )


async def read_record(session: AsyncSession, *, now: datetime, identifier: str) -> OaiRecord | None:
    row = (await session.execute(_ONE, {"now": now, "identifier": identifier})).first()
    return _record(tuple(row)) if row is not None else None


async def list_records(
    session: AsyncSession, *, now: datetime, filters: ListFilters, after: str | None, limit: int
) -> list[OaiRecord]:
    """At most `limit` records after the identifier `after`, by identifier."""
    rows = await session.execute(
        _LIST,
        {
            "now": now,
            "set_spec": filters.set_spec,
            "date_from": filters.date_from,
            "date_until": filters.date_until,
            "after": after,
            "limit": limit,
        },
    )
    return [_record(tuple(row)) for row in rows]


async def list_sets(session: AsyncSession) -> list[OaiSet]:
    rows = await session.execute(_SETS)
    return [OaiSet(spec=slug, name=name) for slug, name in rows]


async def earliest_datestamp(session: AsyncSession) -> datetime | None:
    value = (await session.execute(_EARLIEST)).scalar_one()
    return value if isinstance(value, datetime) else None
