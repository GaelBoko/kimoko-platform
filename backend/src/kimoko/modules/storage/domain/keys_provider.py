"""Port of the key service (E3.2; SEC-05, SECURITY_MODEL.md §9.3).

A key encryption key (KEK) per organisation never leaves the provider. A data key (DEK) is
generated for a purpose (an archived page, an organisation's working files), used in memory while
an operation lasts, and stored only in its wrapped form with the `kek_ref` that wrapped it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

__all__ = ["DataKey", "KeyProvider", "KeyProviderError"]


class KeyProviderError(Exception):
    """The provider cannot wrap or unwrap: unreachable, unknown key version, wrong key."""


@dataclass(frozen=True, slots=True)
class DataKey:
    plaintext: bytes = field(repr=False)  # never logged
    wrapped: bytes
    kek_ref: str  # e.g. 'transit/keys/org-<id>:v3' (page_key.kek_ref)


class KeyProvider(Protocol):
    async def generate_data_key(self, organization_id: UUID) -> DataKey: ...

    async def unwrap(self, organization_id: UUID, wrapped: bytes, kek_ref: str) -> bytes:
        """The DEK of a wrapped key; `kek_ref` selects the KEK version that wrapped it."""
        ...
