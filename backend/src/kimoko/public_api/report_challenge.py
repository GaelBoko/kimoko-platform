"""The light anti-robot proof of the report form (API-18; E12.2a, ADR 0086).

`GET /public/v1/reports/challenge` hands out a token: an issue time and a random nonce, signed
with HMAC-SHA256. `POST /public/v1/reports` takes it back once, between 3 seconds (a form filled
by a person) and 30 minutes after it was issued. No third party; the spent nonces live in the
memory of the instance, like the rate limits (ADR 0074): with several instances a token may be
spent once on each, and the rate limit still counts every report.

The key is its own secret (`REPORT_CHALLENGE_KEY_FILE`), mounted in `public-api` only, one key per
line for a rotation; the private zone never sees it (INV-3).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from collections.abc import Sequence
from typing import Final

from kimoko.core import clock

__all__ = ["MAX_AGE_SECONDS", "MIN_AGE_SECONDS", "ReportChallenges"]

MIN_AGE_SECONDS: Final = 3
MAX_AGE_SECONDS: Final = 30 * 60
_CONTEXT: Final = b"kimoko.report-challenge.v1\x00"
_NONCE_BYTES: Final = 16
_SWEEP_EVERY: Final = 10_000


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class ReportChallenges:
    """Issue and spend the tokens. The first key signs; every key verifies (rotation)."""

    def __init__(self, keys: Sequence[bytes]) -> None:
        if not keys or any(len(k) < 32 for k in keys):
            raise ValueError("report challenge keys must hold at least 32 bytes")
        self._keys = tuple(keys)
        self._spent: dict[bytes, int] = {}  # nonce -> issue time, until it is too old anyway

    def _mac(self, key: bytes, payload: bytes) -> bytes:
        return hmac.new(key, _CONTEXT + payload, hashlib.sha256).digest()

    def issue(self) -> str:
        issued = int(clock.now().timestamp())
        payload = issued.to_bytes(8, "big") + secrets.token_bytes(_NONCE_BYTES)
        return _b64(payload + self._mac(self._keys[0], payload))

    def spend(self, token: str) -> bool:
        """True once for a well-signed token of the right age; False otherwise, never raises."""
        try:
            raw = _unb64(token)
        except ValueError:
            return False
        if len(raw) != 8 + _NONCE_BYTES + 32:
            return False
        payload, mac = raw[: 8 + _NONCE_BYTES], raw[8 + _NONCE_BYTES :]
        if not any(hmac.compare_digest(mac, self._mac(key, payload)) for key in self._keys):
            return False
        issued = int.from_bytes(payload[:8], "big")
        now = int(clock.now().timestamp())
        if not MIN_AGE_SECONDS <= now - issued <= MAX_AGE_SECONDS:
            return False
        nonce = payload[8:]
        if len(self._spent) >= _SWEEP_EVERY:
            self._spent = {n: t for n, t in self._spent.items() if now - t <= MAX_AGE_SECONDS}
        if nonce in self._spent:
            return False
        self._spent[nonce] = issued
        return True
