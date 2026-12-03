"""Hashing building blocks (ARCHITECTURE.md §7): SHA-256 and canonical JSON (RFC 8785, JCS).

Canonical JSON is the byte form that every chained or sealed structure is hashed over (audit
journal, later page manifests): keys sorted by UTF-16 code units, no whitespace, UTF-8,
ECMAScript number and string serialisation. It is delegated to the `rfc8785` library (Trail of
Bits, Apache-2.0) rather than approximated with `json.dumps`, whose escaping and key order
differ on edge cases. Streaming SHA-256 of large files arrives with storage (E3).
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from typing import Final

import rfc8785

HEX_DIGEST_LENGTH: Final = 64

# Values that canonical JSON accepts here. Floats are excluded on purpose: their textual form is
# a classic source of verification drift, and no hashed structure of Kimoko needs them.
type JsonValue = str | int | bool | Sequence[JsonValue] | Mapping[str, JsonValue] | None


class NotCanonicalizableError(ValueError):
    """The value cannot be serialised as canonical JSON (float, unsafe integer, other type)."""


def canonical_json(value: JsonValue) -> bytes:
    """RFC 8785 serialisation of `value`."""
    _check(value)
    try:
        return rfc8785.dumps(value)
    except (rfc8785.CanonicalizationError, TypeError, ValueError) as exc:
        raise NotCanonicalizableError(str(exc)) from exc


def sha256_hex(data: bytes) -> str:
    """Lower-case hexadecimal SHA-256 of `data`."""
    return hashlib.sha256(data).hexdigest()


_MAX_SAFE_INTEGER: Final = 2**53 - 1


def _check(value: object) -> None:
    if value is None or isinstance(value, (str, bool)):
        return
    if isinstance(value, int):
        if abs(value) > _MAX_SAFE_INTEGER:
            raise NotCanonicalizableError(
                "integer outside the interoperable range (RFC 8785 §3.2.2.3)"
            )
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise NotCanonicalizableError("object keys are strings")
            _check(item)
        return
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        for item in value:
            _check(item)
        return
    raise NotCanonicalizableError(f"type not allowed in canonical JSON: {type(value).__name__}")
