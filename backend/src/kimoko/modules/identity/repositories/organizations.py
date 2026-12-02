"""Organisations (DATABASE_DESIGN.md §6): a global table without RLS."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class OrganizationRecord:
    id: UUID
    slug: str


_MAIN = text("SELECT id, slug FROM app.organization WHERE is_main")
# `settings` keeps its empty default: DOMAIN_MODEL §14 defaults apply when a value is absent.
# A concurrent bootstrap loses on uq_organization_one_main or uq_organization_slug and inserts
# nothing; the caller then reads the winner's row.
_INSERT_MAIN = text(
    "INSERT INTO app.organization (id, slug, name, is_main, hosting_country)"
    " VALUES (:id, :slug, :name, true, :country) ON CONFLICT DO NOTHING"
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
