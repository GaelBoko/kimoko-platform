"""Endpoints of `identity` (API_SPECIFICATION.md §8.1). No rule and no rights check here
(CLAUDE.md §7.2): the services decide, with `AccessPolicy` where a permission applies."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import idempotency
from kimoko.core.idempotency import IdempotentRequest, IdempotentResponse, StoredResponse
from kimoko.core.pagination import CursorCodec, clamp_limit, cursor_codec
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.identity.api import (
    access_policy,
    authenticated_user,
    database_sessions,
    idempotency_key,
    identity_provider,
)
from kimoko.modules.identity.repositories.invitations import InvitationRecord
from kimoko.modules.identity.repositories.memberships import MemberRecord, OwnMembership
from kimoko.modules.identity.repositories.notifications import NotificationRecord
from kimoko.modules.identity.repositories.users import ProfileUpdate
from kimoko.modules.identity.schemas import (
    InvitationIn,
    InvitationOut,
    MemberOut,
    MemberPageOut,
    MemberRolesIn,
    MembershipOut,
    MeOut,
    MeUpdate,
    NotificationOut,
    NotificationPageOut,
    OrganizationOut,
    OrganizationSummary,
    PendingInvitationOut,
)
from kimoko.modules.identity.services.authentication import AuthenticatedUser
from kimoko.modules.identity.services.identity_provider import IdentityProvider
from kimoko.modules.identity.services.invitations import InvitationRequest, InvitationService
from kimoko.modules.identity.services.members import MemberService
from kimoko.modules.identity.services.notifications import NotificationService
from kimoko.modules.identity.services.organizations import OrganizationService
from kimoko.modules.identity.services.profile import MemberProfile, ProfileService

# `Cache-Control: no-store` is set by the proxy on the whole private API (DEPLOYMENT.md §10).
router = APIRouter(tags=["identity"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
User = Annotated[AuthenticatedUser, Depends(authenticated_user)]
Provider = Annotated[IdentityProvider, Depends(identity_provider)]
IdempotencyKey = Annotated[IdempotentRequest | None, Depends(idempotency_key)]


def _me(member: MemberProfile) -> MeOut:
    profile = member.profile
    return MeOut(
        id=profile.id,
        display_name=profile.display_name,
        email=profile.email,
        orcid=profile.orcid,
        locale=profile.locale,
        memberships=[_membership(m) for m in member.memberships],
        default_organization_id=member.default_organization_id,
        platform_roles=list(member.platform_roles),
        pending_invitations=[
            PendingInvitationOut(
                id=i.id,
                organization=OrganizationSummary(
                    id=i.organization_id, slug=i.slug, name=i.name, is_main=i.is_main
                ),
                roles=list(i.roles),
                expires_at=i.expires_at,
            )
            for i in member.pending_invitations
        ],
    )


def _membership(m: OwnMembership) -> MembershipOut:
    return MembershipOut(
        organization=OrganizationSummary(
            id=m.organization_id, slug=m.slug, name=m.name, is_main=m.is_main
        ),
        roles=list(m.roles),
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


@router.post(
    "/me/invitations/{invitation_id}:accept",
    summary="Accepter une invitation",
    description="Crée ou réactive l'adhésion avec les rôles de l'invitation (H-28). Invitation "
    "inconnue, expirée, déjà acceptée ou destinée à un autre compte : 404.",
    response_model=MembershipOut,
)
async def accept_invitation(
    invitation_id: UUID, user: User, sessions: Sessions, provider: Provider, key: IdempotencyKey
) -> JSONResponse:
    def render(membership: OwnMembership) -> StoredResponse:
        return idempotency.render(200, _membership(membership))

    respond = IdempotentResponse(key, render)
    membership = await InvitationService(sessions).accept(
        user, provider, invitation_id, on_commit=respond
    )
    return respond.response(membership)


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
    return MemberPageOut(items=[_member(m) for m in page.items], next_cursor=page.next_cursor)


@router.post(
    "/organizations/{org_id}/invitations",
    status_code=201,
    summary="Inviter une personne dans l'organisation active",
    description="Crée le compte d'identité si besoin et envoie l'e-mail de première connexion "
    "aux comptes qui ne l'ont pas terminée. Réinviter la même adresse met à jour l'invitation "
    "en attente (même identifiant).",
    response_model=InvitationOut,
)
async def create_invitation(
    org_id: UUID,
    body: InvitationIn,
    policy: Annotated[AccessPolicy, Depends(access_policy)],
    sessions: Sessions,
    provider: Provider,
    key: IdempotencyKey,
) -> JSONResponse:
    def render(record: InvitationRecord) -> StoredResponse:
        out = InvitationOut(
            id=record.id, email=record.email, roles=list(record.roles), expires_at=record.expires_at
        )
        return idempotency.render(201, out)

    respond = IdempotentResponse(key, render)
    request = InvitationRequest(email=body.email, roles=frozenset(body.roles))
    record = await InvitationService(sessions).invite(
        policy, provider, org_id, request, on_commit=respond
    )
    return respond.response(record)


@router.put(
    "/organizations/{org_id}/members/{user_id}/roles", summary="Remplacer les rôles d'un membre"
)
async def put_member_roles(
    org_id: UUID,
    user_id: UUID,
    body: MemberRolesIn,
    policy: Annotated[AccessPolicy, Depends(access_policy)],
    sessions: Sessions,
    cursors: Annotated[CursorCodec, Depends(cursor_codec)],
    provider: Annotated[IdentityProvider, Depends(identity_provider)],
) -> MemberOut:
    record = await MemberService(sessions, cursors).set_roles(
        policy, provider, org_id, user_id, frozenset(body.roles)
    )
    return _member(record)


@router.delete(
    "/organizations/{org_id}/members/{user_id}",
    status_code=204,
    summary="Révoquer l'adhésion d'un membre",
)
async def delete_member(
    org_id: UUID,
    user_id: UUID,
    policy: Annotated[AccessPolicy, Depends(access_policy)],
    sessions: Sessions,
    cursors: Annotated[CursorCodec, Depends(cursor_codec)],
) -> Response:
    await MemberService(sessions, cursors).remove(policy, org_id, user_id)
    return Response(status_code=204)


@router.get(
    "/notifications",
    summary="Mes notifications dans l'organisation active",
    description="Les plus récentes d'abord ; `unread=true` : non lues seulement (DB-20).",
)
async def list_notifications(
    policy: Annotated[AccessPolicy, Depends(access_policy)],
    sessions: Sessions,
    cursors: Annotated[CursorCodec, Depends(cursor_codec)],
    unread: Annotated[bool, Query()] = False,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> NotificationPageOut:
    page = await NotificationService(sessions, cursors).list(
        policy, unread=unread, limit=clamp_limit(limit), cursor=cursor
    )
    return NotificationPageOut(
        items=[_notification(n) for n in page.items], next_cursor=page.next_cursor
    )


@router.post(
    "/notifications/{notification_id}/read",
    status_code=204,
    summary="Marquer une notification comme lue",
    description="Déjà lue : la première date est gardée. Inconnue ou adressée à un autre : 404.",
)
async def read_notification(
    notification_id: UUID,
    policy: Annotated[AccessPolicy, Depends(access_policy)],
    sessions: Sessions,
    cursors: Annotated[CursorCodec, Depends(cursor_codec)],
) -> Response:
    await NotificationService(sessions, cursors).mark_read(policy, notification_id)
    return Response(status_code=204)


def _notification(record: NotificationRecord) -> NotificationOut:
    return NotificationOut(
        id=record.id,
        kind=record.kind,
        object_type=record.object_type,
        object_id=record.object_id,
        params=record.params,
        created_at=record.created_at,
        read_at=record.read_at,
    )


def _member(record: MemberRecord) -> MemberOut:
    return MemberOut(
        user_id=record.user_id,
        display_name=record.display_name,
        email=record.email,
        roles=list(record.roles),
        joined_at=record.joined_at,
    )
