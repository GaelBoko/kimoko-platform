"""Signed tokens that bind a confirmation to what the person saw (API_SPECIFICATION.md §9.1, R5).

An action token is issued by a preview and redeemed by the action that follows (archiving a page,
later withdrawing one). HS256 (PyJWT) with the rotating secret `ACTION_TOKEN_HMAC_KEY_FILE`: the
first line signs, every line verifies (DEPLOYMENT.md §8.3). The header carries a `kid`, a short
fingerprint of the signing key, so a rotation is read without trying every key.

A token holds identifiers and digests only, never documentary content (INV-6). It is bound to one
`purpose`, one organisation and one user: a token of another purpose, of another user or past its
expiry never verifies. Every defect is the same `InvalidActionTokenError`, without detail; the
caller turns it into the error code of its action. Time comes from `core.clock`.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Final
from uuid import UUID

import jwt

from kimoko.core import clock

__all__ = [
    "ActionClaims",
    "ActionPurpose",
    "ActionTokens",
    "InvalidActionTokenError",
]

ALGORITHM: Final = "HS256"
MIN_KEY_BYTES: Final = 32
_RESERVED: Final = frozenset({"purpose", "org", "uid", "iat", "exp", "iss"})
_ISSUER: Final = "kimoko-action"


class ActionPurpose(StrEnum):
    ARCHIVE = "archive"
    EXPORT_DOWNLOAD = "export_download"  # the 60 s link of a document export (E13.4b, ADR 0093)


class InvalidActionTokenError(Exception):
    """Forged, expired, of another purpose or malformed: the cause is never told."""


@dataclass(frozen=True, slots=True)
class ActionClaims:
    purpose: ActionPurpose
    organization_id: UUID
    user_id: UUID
    data: Mapping[str, str]  # what the action binds (page, digests...): strings only
    issued_at: datetime
    expires_at: datetime


def _kid(key: bytes) -> str:
    return hashlib.sha256(b"kimoko-action-kid" + key).hexdigest()[:8]


class ActionTokens:
    def __init__(self, keys: Sequence[bytes]) -> None:
        if not keys:
            raise ValueError("At least one action token key is required")
        if any(len(key) < MIN_KEY_BYTES for key in keys):
            raise ValueError(f"Action token keys must be at least {MIN_KEY_BYTES} bytes")
        self._signing = keys[0]
        self._by_kid = {_kid(key): key for key in keys}

    def issue(
        self,
        purpose: ActionPurpose,
        *,
        organization_id: UUID,
        user_id: UUID,
        data: Mapping[str, str],
        ttl: timedelta,
    ) -> tuple[str, datetime]:
        """The token and its expiry."""
        if _RESERVED & data.keys() or not all(isinstance(v, str) for v in data.values()):
            raise ValueError("invalid action token data")
        issued = clock.now()
        expires = issued + ttl
        claims = {
            **data,
            "iss": _ISSUER,
            "purpose": purpose.value,
            "org": str(organization_id),
            "uid": str(user_id),
            "iat": int(issued.timestamp()),
            "exp": int(expires.timestamp()),
        }
        token = jwt.encode(
            claims, self._signing, algorithm=ALGORITHM, headers={"kid": _kid(self._signing)}
        )
        return token, expires

    @staticmethod
    def subject(token: str) -> tuple[UUID, UUID]:
        """(organisation, user) a token names, **unverified**: only to open the transaction in
        which `verify` is then called (a link redeemed without a session, E13.4b)."""
        try:
            body = jwt.decode(token, options={"verify_signature": False})
            return UUID(str(body["org"])), UUID(str(body["uid"]))
        except (jwt.PyJWTError, KeyError, ValueError, TypeError):
            raise InvalidActionTokenError from None

    def verify(
        self, token: str, purpose: ActionPurpose, *, organization_id: UUID, user_id: UUID
    ) -> ActionClaims:
        """The claims of a token issued for this purpose, organisation and user, still valid."""
        try:
            header = jwt.get_unverified_header(token)
            key = self._by_kid.get(str(header.get("kid")))
            if key is None or header.get("alg") != ALGORITHM:
                raise InvalidActionTokenError
            body = jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                issuer=_ISSUER,
                # Time is checked below against core.clock (CLAUDE.md §9.2).
                options={
                    "require": ["exp", "iat", "iss", "purpose", "org", "uid"],
                    "verify_exp": False,
                    "verify_iat": False,
                },
            )
            exp, iat = body["exp"], body["iat"]
            if not isinstance(exp, int) or not isinstance(iat, int):
                raise InvalidActionTokenError
            if clock.now().timestamp() > exp:
                raise InvalidActionTokenError
            claims = ActionClaims(
                purpose=ActionPurpose(body["purpose"]),
                organization_id=UUID(body["org"]),
                user_id=UUID(body["uid"]),
                data={k: v for k, v in body.items() if k not in _RESERVED and isinstance(v, str)},
                issued_at=datetime.fromtimestamp(iat, UTC),
                expires_at=datetime.fromtimestamp(exp, UTC),
            )
        except (jwt.PyJWTError, KeyError, ValueError, TypeError):
            raise InvalidActionTokenError from None
        if (
            claims.purpose is not purpose
            or claims.organization_id != organization_id
            or claims.user_id != user_id
        ):
            raise InvalidActionTokenError
        return claims
