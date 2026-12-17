"""Who and where a seal names (E5.4b): the organisation slug and the signing member's name and
ORCID, read in the transaction of the archiving. The manifest freezes them at that instant."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.identity.repositories import organizations, users

__all__ = ["Signatory", "organization_settings", "signatory"]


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


async def organization_settings(uow: UnitOfWork, organization_id: UUID) -> Mapping[str, object]:
    """The settings of the organisation of the transaction (DOMAIN_MODEL §14: an absent value
    takes its default, which is for the caller to apply)."""
    organization = await organizations.detail(uow.session, organization_id)
    if organization is None:
        raise KimokoError(ErrorCode.NOT_FOUND)
    return organization.settings
