"""Calls of the moderation functions (DATABASE_DESIGN.md §15.3, DB-25; E13.5c, ADR 0095).

`app.platform_publication_locate` and `app.platform_publication_find` are `SECURITY DEFINER`:
they refuse to run outside the platform scope, read one organisation at a time under its own RLS
and restore the platform scope before returning. They return the identifier, the organisation
and the state of a `published` or `suspended` publication, nothing else.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.publication.domain.moderation import PlatformPublicationTarget
from kimoko.modules.publication.domain.publication_state import PublicationState

__all__ = ["find", "locate"]

_LOCATE = text(
    "SELECT publication_id, organization_id, state::text"
    " FROM app.platform_publication_locate(:publication_id)"
)
_FIND = text(
    "SELECT publication_id, organization_id, state::text"
    " FROM app.platform_publication_find(:org_slug, :slug)"
)


async def locate(session: AsyncSession, publication_id: UUID) -> PlatformPublicationTarget | None:
    row = (await session.execute(_LOCATE, {"publication_id": publication_id})).first()
    return None if row is None else _target(row[0], row[1], row[2])


async def find(session: AsyncSession, org_slug: str, slug: str) -> PlatformPublicationTarget | None:
    row = (await session.execute(_FIND, {"org_slug": org_slug, "slug": slug})).first()
    return None if row is None else _target(row[0], row[1], row[2])


def _target(
    publication_id: object, organization_id: object, state: str
) -> PlatformPublicationTarget:
    return PlatformPublicationTarget(
        UUID(str(publication_id)), UUID(str(organization_id)), PublicationState(state)
    )
