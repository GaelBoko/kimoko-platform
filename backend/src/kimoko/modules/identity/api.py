"""Facade of module `identity`: the only entry point for other modules (ARCHITECTURE.md §6.3).

`authenticated_user` is the FastAPI dependency of every authenticated route (API_SPECIFICATION.md
§3.1): it verifies the bearer token with `app.state.token_verifier` (E1.2b) and resolves the
member with `app.state.sessions`, both set by `main_api.build_app`. It checks no permission
(CLAUDE.md §10.1): that is `AccessPolicy` (E1.3), which calls `require_second_factor` (SEC-01).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Header, Request

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.tokens import TokenVerifier, bearer_token
from kimoko.modules.identity.domain.second_factor import (
    SENSITIVE_ROLES,
    require_second_factor,
    requires_second_factor,
)
from kimoko.modules.identity.services.authentication import (
    AuthenticatedUser,
    AuthenticationService,
)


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


__all__ = (
    "SENSITIVE_ROLES",
    "AuthenticatedUser",
    "AuthenticationService",
    "authenticated_user",
    "require_second_factor",
    "requires_second_factor",
)
