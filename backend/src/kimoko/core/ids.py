"""Identifiers: UUIDv7 (RFC 9562), the only way to create one (CLAUDE.md §9.2, H-18).

Layout: 48-bit Unix time in milliseconds, version 7, 12-bit `rand_a`, variant, 62-bit `rand_b`.
Within the same millisecond, `rand_a` is used as a counter so identifiers created by one process
stay strictly increasing (RFC 9562 §6.2, method 1). Tests use `DeterministicIdGenerator`.
"""

from __future__ import annotations

import random
import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Protocol
from uuid import RFC_4122, UUID

from kimoko.core import clock

_MAX_RAND_A = 0xFFF


class IdGenerator(Protocol):
    def new_id(self) -> UUID: ...


def _build(unix_ms: int, rand_a: int, rand_b: int) -> UUID:
    value = (unix_ms & 0xFFFF_FFFF_FFFF) << 80
    value |= 0x7 << 76
    value |= (rand_a & _MAX_RAND_A) << 64
    value |= 0b10 << 62
    value |= rand_b & ((1 << 62) - 1)
    return UUID(int=value)


class _MonotonicGenerator:
    """Shared logic: time from `core.clock`, counter in `rand_a` within one millisecond."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_ms = -1
        self._counter = 0

    def _random_bits(self, bits: int) -> int:
        raise NotImplementedError

    def new_id(self) -> UUID:
        with self._lock:
            unix_ms = int(clock.now().timestamp() * 1000)
            if unix_ms <= self._last_ms:
                # Same millisecond (or clock moved back): keep ordering with the counter.
                unix_ms = self._last_ms
                self._counter += 1
                if self._counter > _MAX_RAND_A:
                    unix_ms += 1
                    self._counter = self._random_bits(8)
            else:
                self._counter = self._random_bits(8)  # leaves room for 3840 ids per ms
            self._last_ms = unix_ms
            return _build(unix_ms, self._counter, self._random_bits(62))


class SecureIdGenerator(_MonotonicGenerator):
    def _random_bits(self, bits: int) -> int:
        return secrets.randbits(bits)


class DeterministicIdGenerator(_MonotonicGenerator):
    """Seeded generator for tests: same seed and clock, same identifiers."""

    def __init__(self, seed: int = 0) -> None:
        super().__init__()
        self._random = random.Random(seed)  # noqa: S311 - test determinism, not security

    def _random_bits(self, bits: int) -> int:
        return self._random.getrandbits(bits)


_DEFAULT = SecureIdGenerator()
_current: ContextVar[IdGenerator] = ContextVar("kimoko_id_generator", default=_DEFAULT)


def new_id() -> UUID:
    """A new UUIDv7."""
    return _current.get().new_id()


@contextmanager
def use_id_generator(generator: IdGenerator) -> Iterator[IdGenerator]:
    """Replace the generator for the current context (tests)."""
    token = _current.set(generator)
    try:
        yield generator
    finally:
        _current.reset(token)


def is_uuid7(value: UUID) -> bool:
    return value.version == 7 and value.variant == RFC_4122
