"""Validation of the Keycloak access tokens (SECURITY_MODEL.md §4.3, SEC-01; API_SPECIFICATION §2).

The API trusts nothing in a token but its signature and standard claims: identity (`sub`) and
the second factor (`acr`/`amr`). Roles are never read from the token (they are loaded from the
database on every request, CLAUDE.md §10.1).

- Signature: keys from the realm JWKS (`OIDC_JWKS_URL`, internal address), cached
  `OIDC_JWKS_CACHE_SECONDS`; an unknown `kid` triggers a reload (key rotation). Reload attempts
  are spaced by `_MIN_RELOAD_SECONDS` so random `kid`s or an outage cannot hammer Keycloak; during
  an outage the previous keys keep serving. Only signature keys of the
  allowed algorithms are kept; the algorithm is bound to the key (no `alg` confusion, no `none`,
  no HMAC).
- Claims: `iss` = `OIDC_ISSUER`, `aud` contains `OIDC_AUDIENCE`, `exp` and `nbf` against
  `core.clock` with ±30 s, `sub` present.
- Second factor (H-26, ADR 0014): `acr` in `OIDC_MFA_ACR_VALUES`, or `amr` holding an RFC 8176
  method that is not a password.

Every failure is the same `UNAUTHENTICATED` error, whatever the cause; the cause is logged
without the token (SEC-06).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

import httpx
import jwt
import structlog
from jwt import PyJWK

from kimoko.core import clock
from kimoko.core.errors import ErrorCode, KimokoError

_log = structlog.get_logger("kimoko.security.tokens")

ALLOWED_ALGORITHMS: Final = ("RS256", "ES256")
CLOCK_SKEW: Final = timedelta(seconds=30)
_MIN_RELOAD_SECONDS: Final = 30.0
_JWKS_TIMEOUT_SECONDS: Final = 5.0

# H-26: RFC 8176 methods that attest a factor other than the password.
SECOND_FACTOR_AMR: Final = frozenset({"mfa", "otp", "hwk", "swk", "sms"})


@dataclass(frozen=True, slots=True)
class VerifiedToken:
    """What the API may use from a valid access token."""

    subject: str
    email: str | None
    display_name: str | None
    locale: str | None
    mfa: bool


@dataclass(frozen=True, slots=True)
class TokenSettings:
    issuer: str
    audience: str
    jwks_url: str
    jwks_cache_seconds: int
    mfa_acr_values: frozenset[str]


class JwksUnavailableError(RuntimeError):
    """The key set cannot be fetched or is unusable (readiness probe, logs)."""


def _unauthenticated() -> KimokoError:
    return KimokoError(ErrorCode.UNAUTHENTICATED)


def has_second_factor(claims: Mapping[str, object], mfa_acr_values: frozenset[str]) -> bool:
    """SEC-01 / H-26: the token attests a second factor by `acr` or by `amr`."""
    acr = claims.get("acr")
    if isinstance(acr, str) and acr in mfa_acr_values:
        return True
    amr = claims.get("amr")
    if isinstance(amr, list):
        return any(isinstance(method, str) and method in SECOND_FACTOR_AMR for method in amr)
    return False


def _keys_from_jwks(document: object) -> dict[str, PyJWK]:
    if not isinstance(document, dict) or not isinstance(document.get("keys"), list):
        raise JwksUnavailableError("malformed key set")
    keys: dict[str, PyJWK] = {}
    for entry in document["keys"]:
        if not isinstance(entry, dict) or entry.get("use", "sig") != "sig":
            continue  # encryption keys (Keycloak RSA-OAEP) never verify a signature
        kid, alg = entry.get("kid"), entry.get("alg")
        if not isinstance(kid, str) or alg not in ALLOWED_ALGORITHMS:
            continue
        try:
            keys[kid] = PyJWK(entry, algorithm=alg)
        except jwt.PyJWTError:
            _log.warning("jwks_key_ignored", kid=kid)
    if not keys:
        raise JwksUnavailableError("no usable signature key")
    return keys


class TokenVerifier:
    """One per process; safe for concurrent requests."""

    def __init__(self, settings: TokenSettings, http: httpx.AsyncClient) -> None:
        self._settings = settings
        self._http = http
        self._keys: dict[str, PyJWK] = {}
        self._loaded_at: datetime | None = None
        self._attempted_at: datetime | None = None
        self._lock = asyncio.Lock()

    async def verify(self, token: str) -> VerifiedToken:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            _log.info("token_rejected", reason="malformed")
            raise _unauthenticated() from None
        kid = header.get("kid")
        if not isinstance(kid, str) or header.get("alg") not in ALLOWED_ALGORITHMS:
            _log.info("token_rejected", reason="header")
            raise _unauthenticated()
        key = await self._key(kid)
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=list(ALLOWED_ALGORITHMS),
                audience=self._settings.audience,
                issuer=self._settings.issuer,
                # Time is checked below against core.clock (CLAUDE.md §9.2).
                options={
                    "require": ["exp", "iss", "aud", "sub"],
                    "verify_exp": False,
                    "verify_nbf": False,
                    "verify_iat": False,
                },
            )
        except jwt.PyJWTError as exc:
            _log.info("token_rejected", reason=type(exc).__name__)
            raise _unauthenticated() from None
        self._check_time(claims)
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            _log.info("token_rejected", reason="subject")
            raise _unauthenticated()
        return VerifiedToken(
            subject=subject,
            email=_optional_str(claims, "email"),
            display_name=_optional_str(claims, "name")
            or _optional_str(claims, "preferred_username"),
            locale=_optional_str(claims, "locale"),
            mfa=has_second_factor(claims, self._settings.mfa_acr_values),
        )

    async def ensure_keys(self) -> None:
        """Readiness: the key set is cached and fresh, or can be fetched now."""
        async with self._lock:
            if not self._fresh():
                await self._reload()

    @staticmethod
    def _check_time(claims: Mapping[str, object]) -> None:
        now = clock.now().timestamp()
        skew = CLOCK_SKEW.total_seconds()
        exp, nbf = claims.get("exp"), claims.get("nbf")
        if not isinstance(exp, int | float) or now > exp + skew:
            _log.info("token_rejected", reason="expired")
            raise _unauthenticated()
        if nbf is not None and (not isinstance(nbf, int | float) or now < nbf - skew):
            _log.info("token_rejected", reason="not_yet_valid")
            raise _unauthenticated()

    def _fresh(self) -> bool:
        return self._age() < self._settings.jwks_cache_seconds

    def _age(self) -> float:
        return _seconds_since(self._loaded_at)

    def _should_reload(self, kid: str) -> bool:
        if not self._keys:
            return True
        stale_or_unknown = not self._fresh() or kid not in self._keys
        return stale_or_unknown and _seconds_since(self._attempted_at) >= _MIN_RELOAD_SECONDS

    async def _key(self, kid: str) -> PyJWK:
        async with self._lock:
            if self._should_reload(kid):
                try:
                    await self._reload()
                except JwksUnavailableError:
                    # Keep serving the previous keys rather than failing every request.
                    if not self._keys:
                        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE) from None
            key = self._keys.get(kid)
        if key is None:
            _log.info("token_rejected", reason="unknown_kid")
            raise _unauthenticated()
        return key

    async def _reload(self) -> None:
        self._attempted_at = clock.now()
        try:
            response = await self._http.get(self._settings.jwks_url, timeout=_JWKS_TIMEOUT_SECONDS)
            response.raise_for_status()
            document = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            _log.warning("jwks_unavailable", error=type(exc).__name__)
            raise JwksUnavailableError("key set unreachable") from None
        self._keys = _keys_from_jwks(document)
        self._loaded_at = clock.now()


def _seconds_since(instant: datetime | None) -> float:
    return float("inf") if instant is None else (clock.now() - instant).total_seconds()


def _optional_str(claims: Mapping[str, object], name: str) -> str | None:
    value = claims.get(name)
    return value if isinstance(value, str) and value else None


def bearer_token(authorization: str | None) -> str:
    """The token of an `Authorization: Bearer <jwt>` header, or `UNAUTHENTICATED`."""
    if authorization is None:
        raise _unauthenticated()
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauthenticated()
    return token.strip()


__all__: Sequence[str] = (
    "ALLOWED_ALGORITHMS",
    "JwksUnavailableError",
    "TokenSettings",
    "TokenVerifier",
    "VerifiedToken",
    "bearer_token",
    "has_second_factor",
)
