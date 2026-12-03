"""Keycloak administration API through the limited client `kimoko-admin` (SECURITY_MODEL §3, §4.4).

- Access token: `client_credentials` grant of the service account (`manage-users`,
  `view-users` only, realm-kimoko.json), cached until 30 s before it expires.
- Accounts: created enabled, e-mail not verified, with the required actions `VERIFY_EMAIL` and
  `UPDATE_PASSWORD`; the username is the e-mail. A creation that conflicts with an existing
  account returns that account (idempotent).
- Second factor: membership of the group `mfa-required` (H-27, ADR 0015), resolved once by its
  exact name.

Any transport error or unexpected answer is logged with the operation and the HTTP status only
(no e-mail, no token: SEC-06) and becomes `503 SERVICE_UNAVAILABLE`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import timedelta
from typing import Final

import httpx
import structlog
from pydantic import SecretStr

from kimoko.core import clock
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.identity.services.identity_provider import IdentityAccount

_log = structlog.get_logger("kimoko.identity.keycloak")

MFA_GROUP: Final = "mfa-required"
SETUP_ACTIONS: Final = ("VERIFY_EMAIL", "UPDATE_PASSWORD")
# Lifetime of the setup link sent by e-mail.
SETUP_LINK_LIFESPAN: Final = timedelta(days=3)
_TIMEOUT_SECONDS: Final = 10.0
_TOKEN_MARGIN: Final = timedelta(seconds=30)


@dataclass(frozen=True, slots=True)
class KeycloakAdminSettings:
    base_url: str  # internal address, e.g. http://keycloak:8080
    realm: str
    client_id: str
    client_secret: SecretStr


class _Unexpected(Exception):
    def __init__(self, operation: str, status: int | None) -> None:
        super().__init__(operation)
        self.operation = operation
        self.status = status


class KeycloakAdminClient:
    """`IdentityProvider` backed by the Keycloak administration REST API."""

    def __init__(self, settings: KeycloakAdminSettings, http: httpx.AsyncClient) -> None:
        self._settings = settings
        self._http = http
        base = settings.base_url.rstrip("/")
        self._token_url = f"{base}/realms/{settings.realm}/protocol/openid-connect/token"
        self._admin = f"{base}/admin/realms/{settings.realm}"
        self._token: str | None = None
        self._token_expiry = clock.now()
        self._group_id: str | None = None
        self._lock = asyncio.Lock()

    # --- IdentityProvider -------------------------------------------------------------------

    async def find_account(self, email: str) -> IdentityAccount | None:
        return await self._guard("find_account", self._find(email))

    async def create_account(self, email: str) -> IdentityAccount:
        return await self._guard("create_account", self._create(email))

    async def send_setup_email(self, subject: str) -> None:
        await self._guard("send_setup_email", self._send_setup_email(subject))

    async def require_second_factor(self, subject: str, *, required: bool) -> None:
        await self._guard("require_second_factor", self._set_mfa_group(subject, required))

    # --- Operations -------------------------------------------------------------------------

    async def _find(self, email: str) -> IdentityAccount | None:
        response = await self._request(
            "GET", "/users", params={"email": email, "exact": "true", "briefRepresentation": "true"}
        )
        self._expect(response, "find_account", 200)
        wanted = email.casefold()
        for user in response.json():
            if isinstance(user, dict) and str(user.get("email", "")).casefold() == wanted:
                return IdentityAccount(
                    subject=str(user["id"]),
                    email=str(user["email"]),
                    needs_setup=user.get("emailVerified") is not True,
                )
        return None

    async def _create(self, email: str) -> IdentityAccount:
        response = await self._request(
            "POST",
            "/users",
            json={
                "username": email,
                "email": email,
                "enabled": True,
                "emailVerified": False,
                "requiredActions": list(SETUP_ACTIONS),
            },
        )
        if response.status_code == 409:
            existing = await self._find(email)
            if existing is not None:
                return existing
        self._expect(response, "create_account", 201)
        subject = response.headers.get("Location", "").rstrip("/").rsplit("/", 1)[-1]
        if not subject:
            raise _Unexpected("create_account", response.status_code)
        # Keycloak stores e-mails in lower case: answer as `find_account` would.
        return IdentityAccount(subject=subject, email=email.lower(), needs_setup=True)

    async def _send_setup_email(self, subject: str) -> None:
        response = await self._request(
            "PUT",
            f"/users/{subject}/execute-actions-email",
            params={"lifespan": str(int(SETUP_LINK_LIFESPAN.total_seconds()))},
            json=list(SETUP_ACTIONS),
        )
        self._expect(response, "send_setup_email", 204)

    async def _set_mfa_group(self, subject: str, required: bool) -> None:
        group = await self._mfa_group_id()
        method = "PUT" if required else "DELETE"
        response = await self._request(method, f"/users/{subject}/groups/{group}")
        self._expect(response, "require_second_factor", 204)

    async def _mfa_group_id(self) -> str:
        if self._group_id is None:
            response = await self._request(
                "GET", "/groups", params={"search": MFA_GROUP, "exact": "true"}
            )
            self._expect(response, "mfa_group", 200)
            for group in response.json():
                if isinstance(group, dict) and group.get("name") == MFA_GROUP:
                    self._group_id = str(group["id"])
            if self._group_id is None:
                raise _Unexpected("mfa_group", response.status_code)
        return self._group_id

    # --- Transport --------------------------------------------------------------------------

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json: object = None,
    ) -> httpx.Response:
        for attempt in range(2):
            token = await self._access_token()
            response = await self._http.request(
                method,
                f"{self._admin}{path}",
                params=params,
                json=json,
                headers={"Authorization": f"Bearer {token}"},
                timeout=_TIMEOUT_SECONDS,
            )
            if response.status_code != 401 or attempt:
                return response
            self._token = None  # revoked or expired early: one fresh token, once
        raise AssertionError("unreachable")  # pragma: no cover

    async def _access_token(self) -> str:
        async with self._lock:
            if self._token is not None and clock.now() < self._token_expiry:
                return self._token
            response = await self._http.post(
                self._token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": self._settings.client_id,
                    "client_secret": self._settings.client_secret.get_secret_value(),
                },
                timeout=_TIMEOUT_SECONDS,
            )
            self._expect(response, "access_token", 200)
            body = response.json()
            token = body.get("access_token") if isinstance(body, dict) else None
            if not isinstance(token, str):
                raise _Unexpected("access_token", response.status_code)
            lifetime = timedelta(seconds=int(body.get("expires_in", 60)))
            self._token = token
            self._token_expiry = clock.now() + lifetime - _TOKEN_MARGIN
            return token

    @staticmethod
    def _expect(response: httpx.Response, operation: str, status: int) -> None:
        if response.status_code != status:
            raise _Unexpected(operation, response.status_code)

    @staticmethod
    async def _guard[T](operation: str, call: Awaitable[T]) -> T:
        try:
            return await call
        except _Unexpected as exc:
            _log.error("keycloak_admin_failed", operation=exc.operation, status=exc.status)
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            _log.error("keycloak_admin_failed", operation=operation, error=type(exc).__name__)
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
