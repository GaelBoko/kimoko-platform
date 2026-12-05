"""`LocalKeyProvider`: dev and pilot, behind the same port as OpenBao (SEC-05).

The KEK of an organisation is derived from the master key with HKDF-SHA256 (`info` names the
organisation and the version), so it is never stored. A DEK is wrapped with AES-256-GCM, the
authenticated data being the `kek_ref` and the organisation: a wrapped key does not unwrap under
another organisation. Version 1 only; a new master key means a re-wrap, like a rotation.
"""

from __future__ import annotations

import os
from typing import Final
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from kimoko.modules.storage.domain.envelope import DEK_BYTES
from kimoko.modules.storage.domain.keys_provider import DataKey, KeyProviderError

__all__ = ["LocalKeyProvider"]

_NONCE_BYTES: Final = 12
_MIN_MASTER_BYTES: Final = 32


class LocalKeyProvider:
    def __init__(self, master_key: bytes) -> None:
        if len(master_key) < _MIN_MASTER_BYTES:
            raise ValueError("the master key must be at least 32 bytes")
        self._master = master_key

    @staticmethod
    def kek_ref(organization_id: UUID, version: int = 1) -> str:
        return f"local/keys/org-{organization_id}:v{version}"

    def _kek(self, organization_id: UUID, kek_ref: str) -> bytes:
        if kek_ref != self.kek_ref(organization_id):
            raise KeyProviderError("unknown key reference")
        return HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=None,
            info=f"kimoko/kek/{kek_ref}".encode(),
        ).derive(self._master)

    async def generate_data_key(self, organization_id: UUID) -> DataKey:
        ref = self.kek_ref(organization_id)
        plaintext = os.urandom(DEK_BYTES)
        nonce = os.urandom(_NONCE_BYTES)
        wrapped = nonce + AESGCM(self._kek(organization_id, ref)).encrypt(
            nonce, plaintext, _aad(organization_id, ref)
        )
        return DataKey(plaintext=plaintext, wrapped=wrapped, kek_ref=ref)

    async def unwrap(self, organization_id: UUID, wrapped: bytes, kek_ref: str) -> bytes:
        kek = self._kek(organization_id, kek_ref)
        try:
            return AESGCM(kek).decrypt(
                wrapped[:_NONCE_BYTES], wrapped[_NONCE_BYTES:], _aad(organization_id, kek_ref)
            )
        except InvalidTag:
            raise KeyProviderError("the key cannot be unwrapped") from None


def _aad(organization_id: UUID, kek_ref: str) -> bytes:
    return f"{organization_id}|{kek_ref}".encode()
