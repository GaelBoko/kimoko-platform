"""Facade of module `identity`: the only entry point for other modules (ARCHITECTURE.md §6.3).

FastAPI dependencies of the private API (API_SPECIFICATION.md §3.1, ARCHITECTURE.md §8.1):

- `authenticated_user`: verifies the bearer token with `app.state.token_verifier` (E1.2b) and
  resolves the member with `app.state.sessions`, both set by `main_api.build_app`;
- `organization_context`: the `TenantContext` of the active organisation (`X-Organization-Id`,
  E1.3), with the member's roles read in the database;
- `access_policy`: the request's `AccessPolicy`, with the module rules of `app.state.policies`
  and the second factor of sensitive roles (`require_second_factor`, SEC-01);
- `platform_context` / `platform_access_policy`: the same for the routes `/platform/*` (DB-04,
  E2.2b): no organisation, `X-Organization-Id` refused, platform roles read in the database;
- `database_sessions`: the session factory of `app.state.sessions`, for the services;
- `idempotency_key` / `required_idempotency_key`: the `Idempotency-Key` of an action `POST`
  (E2.5, `core.idempotency`): replay or `409` before the endpoint, `428` when mandatory;
- `identity_provider`: the Keycloak administration client of `app.state.identity_provider`
  (E1.5c), for the use cases that create accounts or change the `mfa-required` group.

None of them checks a permission (CLAUDE.md §10.1): services call `AccessPolicy`.

E11.3b1: `organization_brief`, the slug, name and portal presentation the publisher writes.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Annotated, Final
from uuid import UUID

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.idempotency import IDEMPOTENCY_HEADER, IdempotencyStore, IdempotentRequest
from kimoko.core.security.access import AccessPolicy, PolicyRegistry, SecondFactorPolicy
from kimoko.core.security.tokens import TokenVerifier, bearer_token
from kimoko.core.tenancy import TenantContext
from kimoko.modules.identity.domain.second_factor import (
    SENSITIVE_ROLES,
    require_second_factor,
    requires_second_factor,
)
from kimoko.modules.identity.providers.keycloak import KeycloakAdminClient, KeycloakAdminSettings
from kimoko.modules.identity.repositories import memberships, organizations
from kimoko.modules.identity.repositories.organizations import (
    OrganizationBrief,
    OrganizationRecord,
    OrganizationSummary,
)
from kimoko.modules.identity.services.authentication import (
    AuthenticatedUser,
    AuthenticationService,
)
from kimoko.modules.identity.services.bootstrap import (
    BootstrapRequest,
    BootstrapResult,
    BootstrapService,
    MainOrganizationConflictError,
)
from kimoko.modules.identity.services.canary import (
    CanaryMember,
    CanaryMemberService,
    MainOrganizationMissingError,
)
from kimoko.modules.identity.services.directory import OrganizationDirectory
from kimoko.modules.identity.services.identity_provider import IdentityAccount, IdentityProvider
from kimoko.modules.identity.services.signatory import (
    Signatory,
    organization_settings,
    signatory,
)
from kimoko.modules.identity.services.tenancy import TenancyService

ORGANIZATION_HEADER: Final = "X-Organization-Id"


class _SensitiveRoles:
    """`SecondFactorPolicy` of `AccessPolicy`, backed by the rule of this module (SEC-01)."""

    def requires(self, role_codes: Iterable[str]) -> bool:
        return requires_second_factor(role_codes)

    def require(self, role_codes: Iterable[str], *, mfa: bool) -> None:
        require_second_factor(role_codes, mfa=mfa)


SECOND_FACTOR: Final[SecondFactorPolicy] = _SensitiveRoles()


def database_sessions(request: Request) -> async_sessionmaker[AsyncSession]:
    """Session factory of the application (`app.state.sessions`), for the services."""
    sessions = getattr(request.app.state, "sessions", None)
    if not isinstance(sessions, async_sessionmaker):
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return sessions


async def authenticated_user(
    request: Request,
    authorization: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> AuthenticatedUser:
    token = bearer_token(authorization)
    verifier = getattr(request.app.state, "token_verifier", None)
    sessions = getattr(request.app.state, "sessions", None)
    if not isinstance(verifier, TokenVerifier) or sessions is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    verified = await verifier.verify(token)
    return await AuthenticationService(sessions).authenticate(verified)


async def organization_context(
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(authenticated_user)],
    organization_id: Annotated[UUID | None, Header(alias=ORGANIZATION_HEADER)] = None,
) -> TenantContext:
    return await TenancyService(database_sessions(request)).organization_context(
        user, organization_id
    )


async def access_policy(
    request: Request, context: Annotated[TenantContext, Depends(organization_context)]
) -> AccessPolicy:
    return _policy(request, context)


async def platform_context(
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(authenticated_user)],
    organization_id: Annotated[
        UUID | None, Header(alias=ORGANIZATION_HEADER, include_in_schema=False)
    ] = None,
) -> TenantContext:
    return await TenancyService(database_sessions(request)).platform_context(
        user, organization_id, header=ORGANIZATION_HEADER
    )


async def platform_access_policy(
    request: Request, context: Annotated[TenantContext, Depends(platform_context)]
) -> AccessPolicy:
    return _policy(request, context)


def _policy(request: Request, context: TenantContext) -> AccessPolicy:
    registry = getattr(request.app.state, "policies", None)
    if not isinstance(registry, PolicyRegistry):
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return AccessPolicy(context, registry, SECOND_FACTOR)


_KEY_DESCRIPTION = (
    "Clé d'idempotence (8 à 128 caractères ; la PWA envoie un UUIDv7) : rejouée avec la même "
    "requête, elle renvoie la première réponse ; avec une autre requête, `409 "
    "IDEMPOTENCY_KEY_REUSED`. Portée : l'utilisateur, 7 jours."
)


async def _idempotent_request(
    request: Request, user: AuthenticatedUser, organization_id: UUID | None, *, required: bool
) -> IdempotentRequest | None:
    return await IdempotencyStore(database_sessions(request)).begin(
        request, user.id, organization_id, required=required
    )


async def idempotency_key(
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(authenticated_user)],
    organization_id: Annotated[
        UUID | None, Header(alias=ORGANIZATION_HEADER, include_in_schema=False)
    ] = None,
    key: Annotated[
        str | None, Header(alias=IDEMPOTENCY_HEADER, description=_KEY_DESCRIPTION)
    ] = None,
) -> IdempotentRequest | None:
    """`Idempotency-Key` accepted (API_SPECIFICATION.md §5.1): `None` without key."""
    return await _idempotent_request(request, user, organization_id, required=False)


async def required_idempotency_key(
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(authenticated_user)],
    organization_id: Annotated[
        UUID | None, Header(alias=ORGANIZATION_HEADER, include_in_schema=False)
    ] = None,
    key: Annotated[
        str | None,
        Header(alias=IDEMPOTENCY_HEADER, description="Obligatoire. " + _KEY_DESCRIPTION),
    ] = None,
) -> IdempotentRequest:
    """`Idempotency-Key` mandatory on a critical action: `428 IDEMPOTENCY_KEY_REQUIRED`."""
    pending = await _idempotent_request(request, user, organization_id, required=True)
    assert pending is not None  # `begin` raised 428 otherwise
    return pending


async def find_active_member(
    uow: UnitOfWork, organization_id: UUID, *, user_id: UUID | None = None, email: str | None = None
) -> UUID | None:
    """The active member of the organisation of the transaction with this id or address."""
    return await memberships.find_active_member(
        uow.session, organization_id, user_id=user_id, email=email
    )


async def member_policy(
    uow: UnitOfWork, organization_id: UUID, user_id: UUID, registry: PolicyRegistry
) -> AccessPolicy | None:
    """The rights of an active member, read from the database as for a request (never from a
    token), for a job that acts for that person (E7.3c): `None` once the membership ended. No
    second factor is attested: an action that needs one stays refused."""
    roles = await memberships.active_roles(uow.session, organization_id, user_id)
    if roles is None:
        return None
    context = TenantContext.for_member(organization_id, user_id, roles, mfa=False)
    return AccessPolicy(context, registry, SECOND_FACTOR)


async def role_holders(uow: UnitOfWork, organization_id: UUID, role: str) -> frozenset[UUID]:
    """The active members of the organisation of the transaction who hold `role` (E12.4a: who
    else could fill a seat of a withdrawal request, H-02)."""
    return await memberships.role_holders(uow.session, organization_id, role)


async def display_names(
    uow: UnitOfWork, organization_id: UUID, user_ids: Sequence[UUID]
) -> dict[UUID, str]:
    """Names of members (past or present) of the organisation of the transaction."""
    return await memberships.display_names(uow.session, organization_id, user_ids)


async def organization_administrators(uow: UnitOfWork, organization_id: UUID) -> frozenset[UUID]:
    """The active `org_admin` of the organisation of the transaction (E12.2a: who is told of a
    visitor's report)."""
    return await memberships.administrators(uow.session, organization_id)


async def members_with_roles(
    uow: UnitOfWork, organization_id: UUID, roles: frozenset[str]
) -> frozenset[UUID]:
    """The active members of the organisation of the transaction holding one of `roles` (E13.2a:
    who is told of an integrity failure)."""
    return await memberships.administrators(uow.session, organization_id, roles)


async def organization_brief(uow: UnitOfWork, organization_id: UUID) -> OrganizationBrief | None:
    """Slug, name and portal presentation of an organisation, for the publisher (E11.3b1). No
    rights check: `organization` is a global table without RLS (DATABASE_DESIGN.md §6) and holds
    no private content; the caller asks for the organisation of the request it publishes."""
    return await organizations.brief(uow.session, organization_id)


def identity_provider(request: Request) -> IdentityProvider:
    provider = getattr(request.app.state, "identity_provider", None)
    if provider is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return provider  # type: ignore[no-any-return]  # set by main_api.build_app


__all__ = (
    "ORGANIZATION_HEADER",
    "SECOND_FACTOR",
    "SENSITIVE_ROLES",
    "AuthenticatedUser",
    "AuthenticationService",
    "BootstrapRequest",
    "BootstrapResult",
    "BootstrapService",
    "CanaryMember",
    "CanaryMemberService",
    "IdentityAccount",
    "IdentityProvider",
    "KeycloakAdminClient",
    "KeycloakAdminSettings",
    "MainOrganizationConflictError",
    "MainOrganizationMissingError",
    "OrganizationBrief",
    "OrganizationDirectory",
    "OrganizationRecord",
    "OrganizationSummary",
    "Signatory",
    "TenancyService",
    "access_policy",
    "authenticated_user",
    "database_sessions",
    "display_names",
    "find_active_member",
    "identity_provider",
    "member_policy",
    "members_with_roles",
    "organization_administrators",
    "organization_brief",
    "organization_context",
    "organization_settings",
    "platform_access_policy",
    "platform_context",
    "require_second_factor",
    "requires_second_factor",
    "role_holders",
    "signatory",
)
