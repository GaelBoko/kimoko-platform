"""Organisations (DATABASE_DESIGN.md §6): a global table without RLS."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class OrganizationRecord:
    id: UUID
    slug: str


@dataclass(frozen=True, slots=True)
class OrganizationDetail:
    id: UUID
    slug: str
    name: str
    is_main: bool
    hosting_country: str
    public_profile: Mapping[str, object]
    settings: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class OrganizationBrief:
    """What the publisher shows of an organisation (E11.3b1): no settings, no hosting country."""

    id: UUID
    slug: str
    name: str
    public_profile: Mapping[str, object]  # the presentation of the portal


@dataclass(frozen=True, slots=True)
class OrganizationSummary:
    """What the platform supervision shows of an organisation (E13.5b, ADR 0094)."""

    id: UUID
    slug: str
    name: str
    is_canary: bool  # its author is the synthetic subject `canary:<slug>` (ADR 0082)


_BRIEF = text("SELECT id, slug, name, public_profile FROM app.organization WHERE id = :id")
_DETAIL = text(
    "SELECT id, slug, name, is_main, hosting_country, public_profile, settings"
    " FROM app.organization WHERE id = :id"
)
_MAIN = text("SELECT id, slug FROM app.organization WHERE is_main")
_BY_SLUG = text("SELECT id, slug FROM app.organization WHERE slug = :slug")
_ALL = text("SELECT id, slug FROM app.organization ORDER BY slug")
# `app_user` is a global table too: readable in the platform scope (DB-04).
_SUMMARIES = text(
    "SELECT o.id, o.slug, o.name, EXISTS (SELECT 1 FROM app.app_user u"
    " WHERE u.keycloak_sub = 'canary:' || o.slug) AS is_canary"
    " FROM app.organization o ORDER BY o.slug"
)
# `settings` keeps its empty default: DOMAIN_MODEL §14 defaults apply when a value is absent.
# A concurrent bootstrap loses on uq_organization_one_main or uq_organization_slug and inserts
# nothing; the caller then reads the winner's row.
_INSERT_MAIN = text(
    "INSERT INTO app.organization (id, slug, name, is_main, hosting_country)"
    " VALUES (:id, :slug, :name, true, :country) ON CONFLICT DO NOTHING"
)

_INSERT_OTHER = text(
    "INSERT INTO app.organization (id, slug, name, is_main, hosting_country)"
    " VALUES (:id, :slug, :name, false, :country) ON CONFLICT DO NOTHING RETURNING id"
)


async def main_organization(session: AsyncSession) -> OrganizationRecord | None:
    row = (await session.execute(_MAIN)).one_or_none()
    return None if row is None else OrganizationRecord(id=row.id, slug=row.slug)


async def insert_main_organization(
    session: AsyncSession, organization_id: UUID, *, slug: str, name: str, country: str
) -> None:
    await session.execute(
        _INSERT_MAIN, {"id": organization_id, "slug": slug, "name": name, "country": country}
    )


async def insert_organization(
    session: AsyncSession, organization_id: UUID, *, slug: str, name: str, country: str
) -> bool:
    """An organisation that is not the main one (E11.8): True when this call created it, False
    when the slug was already taken (the caller then reads the existing row)."""
    created = await session.execute(
        _INSERT_OTHER, {"id": organization_id, "slug": slug, "name": name, "country": country}
    )
    return created.scalar_one_or_none() is not None


async def detail(session: AsyncSession, organization_id: UUID) -> OrganizationDetail | None:
    row = (await session.execute(_DETAIL, {"id": organization_id})).one_or_none()
    if row is None:
        return None
    return OrganizationDetail(
        id=row.id,
        slug=row.slug,
        name=row.name,
        is_main=row.is_main,
        hosting_country=row.hosting_country,
        public_profile=dict(row.public_profile),
        settings=dict(row.settings),
    )


async def brief(session: AsyncSession, organization_id: UUID) -> OrganizationBrief | None:
    row = (await session.execute(_BRIEF, {"id": organization_id})).one_or_none()
    if row is None:
        return None
    return OrganizationBrief(
        id=row.id, slug=row.slug, name=row.name, public_profile=dict(row.public_profile)
    )


async def by_slug(session: AsyncSession, slug: str) -> OrganizationRecord | None:
    row = (await session.execute(_BY_SLUG, {"slug": slug})).one_or_none()
    return None if row is None else OrganizationRecord(id=row.id, slug=row.slug)


async def all_organizations(session: AsyncSession) -> list[OrganizationRecord]:
    return [OrganizationRecord(id=row.id, slug=row.slug) for row in await session.execute(_ALL)]


async def summaries(session: AsyncSession) -> list[OrganizationSummary]:
    return [
        OrganizationSummary(id=row.id, slug=row.slug, name=row.name, is_canary=row.is_canary)
        for row in await session.execute(_SUMMARIES)
    ]
