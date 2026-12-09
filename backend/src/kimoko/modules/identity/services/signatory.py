"""Who and where a seal names (E5.4b): the organisation slug and the signing member's name and
ORCID, read in the transaction of the archiving. The manifest freezes them at that instant."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.identity.repositories import organizations, users

__all__ = ["Signatory", "signatory"]


@dataclass(frozen=True, slots=True)
class Signatory:
    organization_slug: str
    display_name: str
    orcid: str | None


async def signatory(uow: UnitOfWork, organization_id: UUID, user_id: UUID) -> Signatory:
    organization = await organizations.detail(uow.session, organization_id)
    profile = await users.profile(uow.session, user_id)
    if organization is None or profile is None:
        raise KimokoError(ErrorCode.NOT_FOUND)
    return Signatory(organization.slug, profile.display_name, profile.orcid)
