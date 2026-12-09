"""JSON values a sealed structure is made of (pure). The domain only builds them: the canonical
serialisation and the digest are I/O-free too but live in `services/fingerprints.py`, since
`domain/` imports nothing from `core` beyond `ids`, `clock` and `errors`."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

__all__ = ["JsonValue"]

# No float: its textual form is a classic source of verification drift (core.hashing).
type JsonValue = str | int | bool | Sequence[JsonValue] | Mapping[str, JsonValue] | None
