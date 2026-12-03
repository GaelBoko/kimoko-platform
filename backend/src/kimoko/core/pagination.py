"""Cursor pagination (API_SPECIFICATION.md §6): opaque, signed, expiring cursors.

A cursor carries the keyset position of the last returned row (e.g. `["2026-11-23T…", "<id>"]`)
and the query fingerprint it belongs to, signed with HMAC-SHA256. Rights filtering happens in
the SQL query *before* the keyset condition (INV-4): a cursor never grants access to anything.
Keys rotate with an overlap period: the first key signs, every key is accepted (DEPLOYMENT.md
§8.3). Each service has its own key (`CURSOR_HMAC_KEY_FILE`).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Final

from fastapi import Request
from pydantic import BaseModel

from kimoko.core import clock, i18n
from kimoko.core.errors import ErrorCode, FieldError, KimokoError

DEFAULT_LIMIT: Final = 50
MAX_LIMIT: Final = 200
MAX_SEARCH_LIMIT: Final = 100
DEFAULT_CURSOR_TTL: Final = timedelta(hours=24)
_MIN_KEY_BYTES: Final = 32
_MAX_CURSOR_CHARS: Final = 2048

JsonScalar = str | int | float | bool | None


class Page[T](BaseModel):
    """Response envelope `{ "items": [...], "next_cursor": "…" | null }`."""

    items: list[T]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class CursorPosition:
    scope: str  # fingerprint of the endpoint, sort and filters the cursor was issued for
    after: tuple[JsonScalar, ...]


def clamp_limit(requested: int | None, *, maximum: int = MAX_LIMIT) -> int:
    if requested is None:
        return min(DEFAULT_LIMIT, maximum)
    if requested < 1 or requested > maximum:
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR,
            field_errors=[FieldError("limit", "INVALID", i18n.translate("validation.INVALID"))],
        )
    return requested


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class CursorCodec:
    def __init__(self, keys: Sequence[bytes], *, ttl: timedelta = DEFAULT_CURSOR_TTL) -> None:
        if not keys:
            raise ValueError("At least one cursor key is required")
        if any(len(key) < _MIN_KEY_BYTES for key in keys):
            raise ValueError(f"Cursor keys must be at least {_MIN_KEY_BYTES} bytes")
        self._keys = tuple(keys)
        self._ttl = ttl

    @staticmethod
    def _sign(key: bytes, payload: bytes) -> bytes:
        return hmac.new(key, payload, hashlib.sha256).digest()

    def encode(self, position: CursorPosition) -> str:
        body = {
            "s": position.scope,
            "a": list(position.after),
            "e": int((clock.now() + self._ttl).timestamp()),
        }
        payload = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return f"{_b64encode(payload)}.{_b64encode(self._sign(self._keys[0], payload))}"

    def decode(self, cursor: str, *, scope: str) -> CursorPosition:
        """Verify and read a cursor; any defect is `400 INVALID_CURSOR`, without detail."""
        invalid = KimokoError(ErrorCode.INVALID_CURSOR)
        if len(cursor) > _MAX_CURSOR_CHARS or cursor.count(".") != 1:
            raise invalid
        encoded_payload, encoded_signature = cursor.split(".")
        try:
            payload = _b64decode(encoded_payload)
            signature = _b64decode(encoded_signature)
        except (binascii.Error, ValueError):
            raise invalid from None
        if not any(hmac.compare_digest(self._sign(k, payload), signature) for k in self._keys):
            raise invalid
        try:
            body = json.loads(payload)
            cursor_scope, after, expires = body["s"], body["a"], body["e"]
        except (ValueError, KeyError, TypeError):
            raise invalid from None
        if not isinstance(after, list) or not isinstance(expires, int) or cursor_scope != scope:
            raise invalid
        if clock.now().timestamp() > expires:
            raise invalid
        return CursorPosition(scope=cursor_scope, after=tuple(after))


def query_scope(endpoint: str, **parameters: JsonScalar) -> str:
    """Fingerprint binding a cursor to its endpoint, sort and filters (no raw values kept)."""
    canonical = json.dumps([endpoint, parameters], separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def cursor_codec(request: Request) -> CursorCodec:
    """FastAPI dependency: the codec of the application (`app.state.cursors`)."""
    codec = getattr(request.app.state, "cursors", None)
    if not isinstance(codec, CursorCodec):
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return codec
