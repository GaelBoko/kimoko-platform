"""The public catalogue: organisations and publications (API_SPECIFICATION.md §10.1).

Only what `pub` holds, and of it only the active publications whose expiry has not passed
(API-17: a withdrawn, suspended or expired publication answers 404; the daily expiry task of
E12 may not have run yet, so the date is checked here too). Static SQL, every value a parameter;
the keyset is applied after the filters, so a cursor never reaches past them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Final, Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "OrganizationRow",
    "PublicationFilters",
    "PublicationRow",
    "Sort",
    "list_organizations",
    "list_publications",
    "read_organization",
    "read_publication",
]

type Sort = Literal["recent", "title", "date"]

_COLUMNS: Final = (
    "SELECT p.id, o.slug, o.name, p.slug, p.title, p.description, p.category, p.doc_type,"
    " p.language, p.document_date_start, p.document_date_end, p.date_precision, p.published_at,"
    " p.public_page_count, p.license, p.download_terms, p.expires_at"
    " FROM pub.publication p JOIN pub.organization o ON o.id = p.organization_id"
    " WHERE p.is_active AND (p.expires_at IS NULL OR p.expires_at > :now)"
)
_FILTERS: Final = (
    " AND (CAST(:org AS text) IS NULL OR o.slug = :org)"
    " AND (CAST(:doc_type AS text) IS NULL OR p.doc_type = :doc_type)"
    " AND (CAST(:category AS text) IS NULL OR p.category = :category)"
    " AND (CAST(:date_from AS date) IS NULL"
    " OR coalesce(p.document_date_end, p.document_date_start) >= :date_from)"
    " AND (CAST(:date_to AS date) IS NULL OR p.document_date_start <= :date_to)"
    " AND (CAST(:q AS text) IS NULL OR p.title ILIKE :q ESCAPE '\\'"
    " OR p.description ILIKE :q ESCAPE '\\')"
)
_LIST: Final = {
    "recent": text(
        _COLUMNS + _FILTERS + " AND (CAST(:a1 AS text) IS NULL"
        " OR (p.published_at, p.id) < (CAST(:a1 AS timestamptz), CAST(:a2 AS uuid)))"
        " ORDER BY p.published_at DESC, p.id DESC LIMIT :limit"
    ),
    "title": text(
        _COLUMNS + _FILTERS + " AND (CAST(:a1 AS text) IS NULL"
        " OR (p.title, p.id) > (CAST(:a1 AS text), CAST(:a2 AS uuid)))"
        " ORDER BY p.title, p.id LIMIT :limit"
    ),
    "date": text(
        _COLUMNS + _FILTERS + " AND (CAST(:a1 AS text) IS NULL"
        " OR (coalesce(p.document_date_start, DATE '9999-12-31'), p.id)"
        " > (CAST(:a1 AS date), CAST(:a2 AS uuid)))"
        " ORDER BY coalesce(p.document_date_start, DATE '9999-12-31'), p.id LIMIT :limit"
    ),
}
_ONE: Final = text(_COLUMNS + " AND o.slug = :org AND p.slug = :slug")
_ORGANIZATIONS: Final = text(
    "SELECT o.slug, o.name, o.presentation FROM pub.organization o"
    " WHERE EXISTS (SELECT 1 FROM pub.publication p WHERE p.organization_id = o.id"
    " AND p.is_active AND (p.expires_at IS NULL OR p.expires_at > :now))"
    " AND (CAST(:after AS text) IS NULL OR o.slug > :after) ORDER BY o.slug LIMIT :limit"
)
_ORGANIZATION: Final = text(
    "SELECT o.slug, o.name, o.presentation FROM pub.organization o WHERE o.slug = :slug"
    " AND EXISTS (SELECT 1 FROM pub.publication p WHERE p.organization_id = o.id"
    " AND p.is_active AND (p.expires_at IS NULL OR p.expires_at > :now))"
)


@dataclass(frozen=True, slots=True)
class OrganizationRow:
    slug: str
    name: str
    presentation: dict[str, object]


@dataclass(frozen=True, slots=True)
class PublicationRow:
    id: UUID
    org_slug: str
    org_name: str
    slug: str
    title: str
    description: str | None
    category: str | None
    doc_type: str | None
    language: str | None
    date_start: date | None
    date_end: date | None
    date_precision: str | None
    published_at: datetime
    public_page_count: int
    license: str | None
    download_terms: str
    expires_at: datetime | None


@dataclass(frozen=True, slots=True)
class PublicationFilters:
    org: str | None = None
    doc_type: str | None = None
    category: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    q: str | None = None


def _like(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def list_organizations(
    session: AsyncSession, *, now: datetime, after: str | None, limit: int
) -> list[OrganizationRow]:
    rows = await session.execute(_ORGANIZATIONS, {"now": now, "after": after, "limit": limit})
    return [OrganizationRow(row[0], row[1], dict(row[2] or {})) for row in rows]


async def read_organization(
    session: AsyncSession, *, now: datetime, slug: str
) -> OrganizationRow | None:
    row = (await session.execute(_ORGANIZATION, {"now": now, "slug": slug})).one_or_none()
    return None if row is None else OrganizationRow(row[0], row[1], dict(row[2] or {}))


async def list_publications(
    session: AsyncSession,
    *,
    now: datetime,
    filters: PublicationFilters,
    sort: Sort,
    after: tuple[str, str] | None,
    limit: int,
) -> list[PublicationRow]:
    params: dict[str, object] = {
        "now": now,
        "org": filters.org,
        "doc_type": filters.doc_type,
        "category": filters.category,
        "date_from": filters.date_from,
        "date_to": filters.date_to,
        "q": _like(filters.q) if filters.q else None,
        "a1": after[0] if after else None,
        "a2": after[1] if after else None,
        "limit": limit,
    }
    rows = await session.execute(_LIST[sort], params)
    return [PublicationRow(*row) for row in rows]


async def read_publication(
    session: AsyncSession, *, now: datetime, org: str, slug: str
) -> PublicationRow | None:
    row = (await session.execute(_ONE, {"now": now, "org": org, "slug": slug})).one_or_none()
    return None if row is None else PublicationRow(*row)
