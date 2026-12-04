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
- `identity_provider`: the Keycloak administration client of `app.state.identity_provider`
  (E1.5c), for the use cases that create accounts or change the `mfa-required` group.

None of them checks a permission (CLAUDE.md §10.1): services call `AccessPolicy`.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Annotated, Final
from uuid import UUID

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.access import AccessPolicy, PolicyRegistry, SecondFactorPolicy
from kimoko.core.security.tokens import TokenVerifier, bearer_token
from kimoko.core.tenancy import TenantContext
from kimoko.modules.identity.domain.second_factor import (
    SENSITIVE_ROLES,
    require_second_factor,
    requires_second_factor,
)
from kimoko.modules.identity.providers.keycloak import KeycloakAdminClient, KeycloakAdminSettings
from kimoko.modules.identity.repositories.organizations import OrganizationRecord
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
from kimoko.modules.identity.services.directory import OrganizationDirectory
from kimoko.modules.identity.services.identity_provider import IdentityAccount, IdentityProvider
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
    "IdentityAccount",
    "IdentityProvider",
    "KeycloakAdminClient",
    "KeycloakAdminSettings",
    "MainOrganizationConflictError",
    "OrganizationDirectory",
    "OrganizationRecord",
    "TenancyService",
    "access_policy",
    "authenticated_user",
    "database_sessions",
    "identity_provider",
    "organization_context",
    "platform_access_policy",
    "platform_context",
    "require_second_factor",
    "requires_second_factor",
)
