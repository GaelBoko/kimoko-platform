"""Signed short-lived download links for private files (E3.5; SECURITY_MODEL §12.5, SEC-10).

Private objects are encrypted at rest (ADR 0021): a presigned URL on the object would hand the
browser ciphertext. The link points to the API instead, which decrypts as a stream and sets the
headers (`nosniff`, `sandbox`, `Content-Disposition`). The link is a bearer capability of 60 s, the
way a presigned URL is: `{claims}.{HMAC}`, the key derived from the organisation's DEK so that no
new secret exists. Pure: no I/O.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import UUID

from kimoko.modules.storage.domain.keys import FileRole

__all__ = [
    "DOWNLOAD_TTL",
    "ORIGINAL_ROLES",
    "DownloadClaims",
    "InvalidDownloadLinkError",
    "inline_allowed",
    "sign",
    "unverified_claims",
    "verified_claims",
]

DOWNLOAD_TTL: Final = timedelta(seconds=60)
# Reading one of these is journaled (`FILE_ACCESSED`): what a person or an import brought in.
ORIGINAL_ROLES: Final = frozenset(
    {
        FileRole.BLOCK_FILE,
        FileRole.IMPORT_ORIGINAL,
        FileRole.CONSENT_PROOF,
        FileRole.ARCHIVAL_RENDITION,
    }
)
_INLINE: Final = frozenset({"application/pdf", "image/jpeg", "image/png", "image/webp"})


class InvalidDownloadLinkError(Exception):
    """Malformed, forged or expired: always answered as `404`."""


@dataclass(frozen=True, slots=True)
class DownloadClaims:
    organization_id: UUID
    file_id: UUID
    expires_at: datetime
    inline: bool
    filename: str


def inline_allowed(media_type: str) -> bool:
    """Only images and PDF are shown in the viewer (with `sandbox`); the rest is downloaded."""
    return media_type in _INLINE


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _mac(key: bytes, payload: str) -> str:
    derived = hmac.new(key, b"kimoko-download-v1", hashlib.sha256).digest()
    return _b64(hmac.new(derived, payload.encode(), hashlib.sha256).digest())


def sign(key: bytes, claims: DownloadClaims) -> str:
    body = json.dumps(
        {
            "o": str(claims.organization_id),
            "f": str(claims.file_id),
            "e": int(claims.expires_at.timestamp()),
            "i": claims.inline,
            "n": claims.filename,
        },
        separators=(",", ":"),
    )
    payload = _b64(body.encode())
    return f"{payload}.{_mac(key, payload)}"


def unverified_claims(token: str) -> DownloadClaims:
    """The claims **before** the signature is checked: only to find the organisation's key."""
    try:
        payload, _, _ = token.partition(".")
        raw = json.loads(_unb64(payload))
        return DownloadClaims(
            organization_id=UUID(raw["o"]),
            file_id=UUID(raw["f"]),
            expires_at=datetime.fromtimestamp(int(raw["e"]), UTC),
            inline=bool(raw["i"]),
            filename=str(raw["n"]),
        )
    except (ValueError, KeyError, TypeError, OverflowError) as error:
        raise InvalidDownloadLinkError from error


def verified_claims(key: bytes, token: str, now: datetime) -> DownloadClaims:
    claims = unverified_claims(token)
    payload, _, signature = token.partition(".")
    if not hmac.compare_digest(_mac(key, payload), signature) or claims.expires_at <= now:
        raise InvalidDownloadLinkError
    return claims
