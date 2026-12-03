"""Endpoints of `identity` (API_SPECIFICATION.md §8.1). No rule and no rights check here
(CLAUDE.md §7.2): the services decide, with `AccessPolicy` where a permission applies."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.pagination import CursorCodec, clamp_limit, cursor_codec
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.identity.api import access_policy, authenticated_user, database_sessions
from kimoko.modules.identity.repositories.users import ProfileUpdate
from kimoko.modules.identity.schemas import (
    MemberOut,
    MemberPageOut,
    MembershipOut,
    MeOut,
    MeUpdate,
    OrganizationOut,
    OrganizationSummary,
)
from kimoko.modules.identity.services.authentication import AuthenticatedUser
from kimoko.modules.identity.services.members import MemberService
from kimoko.modules.identity.services.organizations import OrganizationService
from kimoko.modules.identity.services.profile import MemberProfile, ProfileService

# `Cache-Control: no-store` is set by the proxy on the whole private API (DEPLOYMENT.md §10).
router = APIRouter(tags=["identity"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
User = Annotated[AuthenticatedUser, Depends(authenticated_user)]


def _me(member: MemberProfile) -> MeOut:
    profile = member.profile
    return MeOut(
        id=profile.id,
        display_name=profile.display_name,
        email=profile.email,
        orcid=profile.orcid,
        locale=profile.locale,
        memberships=[
            MembershipOut(
                organization=OrganizationSummary(
                    id=m.organization_id, slug=m.slug, name=m.name, is_main=m.is_main
                ),
                roles=list(m.roles),
            )
            for m in member.memberships
        ],
        default_organization_id=member.default_organization_id,
        platform_roles=list(member.platform_roles),
    )


@router.get("/me", summary="Mon profil, mes adhésions et mes rôles")
async def get_me(user: User, sessions: Sessions) -> MeOut:
    return _me(await ProfileService(sessions).me(user))


@router.patch("/me", summary="Modifier mon profil")
async def patch_me(body: MeUpdate, user: User, sessions: Sessions) -> MeOut:
    fields = body.model_fields_set
    update = ProfileUpdate(
        display_name=body.display_name if "display_name" in fields else None,
        locale=body.locale if "locale" in fields else None,
        orcid=body.orcid,
        set_orcid="orcid" in fields,
    )
    return _me(await ProfileService(sessions).update(user, update))


@router.get("/organizations/{org_id}", summary="Détails de l'organisation active")
async def get_organization(
    org_id: UUID,
    policy: Annotated[AccessPolicy, Depends(access_policy)],
    sessions: Sessions,
) -> OrganizationOut:
    view = await OrganizationService(sessions).get(policy, org_id)
    detail = view.detail
    return OrganizationOut.model_validate(
        {
            "id": detail.id,
            "slug": detail.slug,
            "name": detail.name,
            "is_main": detail.is_main,
            "hosting_country": detail.hosting_country,
            "public_profile": detail.public_profile,
            "settings": view.settings,
            "can": view.can,
        }
    )


@router.get("/organizations/{org_id}/members", summary="Membres de l'organisation active")
async def list_members(
    org_id: UUID,
    policy: Annotated[AccessPolicy, Depends(access_policy)],
    sessions: Sessions,
    cursors: Annotated[CursorCodec, Depends(cursor_codec)],
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> MemberPageOut:
    page = await MemberService(sessions, cursors).list(
        policy, org_id, limit=clamp_limit(limit), cursor=cursor
    )
    return MemberPageOut(
        items=[
            MemberOut(
                user_id=m.user_id,
                display_name=m.display_name,
                email=m.email,
                roles=list(m.roles),
                joined_at=m.joined_at,
            )
            for m in page.items
        ],
        next_cursor=page.next_cursor,
    )
