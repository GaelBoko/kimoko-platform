"""`OpenBaoKeyProvider`: the transit engine holds one KEK per organisation (SEC-05).

`transit/keys/org-<id>` is created on first use (idempotent) and versioned by OpenBao; the wrapped
DEK is the transit ciphertext (`vault:v3:…`), whose version gives the `kek_ref`. The token only
needs `create`/`update` on `transit/keys/org-*`, `transit/datakey/plaintext/org-*` and
`transit/decrypt/org-*` (SECURITY_MODEL.md §9.3); it is read from a mounted secret.
"""

from __future__ import annotations

import base64
import re
from typing import Any, Final
from uuid import UUID

import httpx

from kimoko.modules.storage.domain.keys_provider import DataKey, KeyProviderError

__all__ = ["OpenBaoKeyProvider"]

_VERSION: Final = re.compile(r"^vault:v(\d+):")


class OpenBaoKeyProvider:
    def __init__(
        self, address: str, token: str, *, client: httpx.AsyncClient | None = None
    ) -> None:
        self._client = client or httpx.AsyncClient(
            base_url=address.rstrip("/"), timeout=httpx.Timeout(5.0)
        )
        self._headers = {"X-Vault-Token": token}
        self._ready: set[UUID] = set()

    @staticmethod
    def key_name(organization_id: UUID) -> str:
        return f"org-{organization_id}"

    async def _call(self, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            response = await self._client.post(
                f"/v1/transit/{path}", json=body or {}, headers=self._headers
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            # Status and path only: never the body, which may carry key material.
            raise KeyProviderError(f"key service error on {path.split('/')[0]}") from error
        if not response.content:  # 204: the key already exists or was just created
            return {}
        return dict(response.json().get("data") or {})

    async def _ensure_key(self, organization_id: UUID) -> None:
        if organization_id not in self._ready:
            await self._call(f"keys/{self.key_name(organization_id)}", {"type": "aes256-gcm96"})
            self._ready.add(organization_id)

    async def generate_data_key(self, organization_id: UUID) -> DataKey:
        await self._ensure_key(organization_id)
        name = self.key_name(organization_id)
        data = await self._call(f"datakey/plaintext/{name}", {"bits": 256})
        ciphertext = str(data["ciphertext"])
        match = _VERSION.match(ciphertext)
        if match is None:
            raise KeyProviderError("unexpected key service answer")
        return DataKey(
            plaintext=base64.b64decode(data["plaintext"]),
            wrapped=ciphertext.encode(),
            kek_ref=f"transit/keys/{name}:v{match.group(1)}",
        )

    async def unwrap(self, organization_id: UUID, wrapped: bytes, kek_ref: str) -> bytes:
        name = self.key_name(organization_id)
        if not kek_ref.startswith(f"transit/keys/{name}:v"):
            raise KeyProviderError("unknown key reference")
        data = await self._call(f"decrypt/{name}", {"ciphertext": wrapped.decode()})
        return base64.b64decode(data["plaintext"])

    async def aclose(self) -> None:
        await self._client.aclose()
