"""Key providers: local KEK derivation and OpenBao transit (E3.2; SEC-05)."""

from __future__ import annotations

import base64
import json
import re
from uuid import UUID

import httpx
import pytest

from kimoko.modules.storage.domain.keys_provider import KeyProviderError
from kimoko.modules.storage.providers.local_keys import LocalKeyProvider
from kimoko.modules.storage.providers.openbao_keys import OpenBaoKeyProvider

ORG = UUID("0193a1b2-0000-7000-8000-000000000f31")
OTHER = UUID("0193a1b2-0000-7000-8000-000000000f32")
MASTER = b"m" * 48


async def test_local_data_keys_round_trip_and_are_fresh():
    provider = LocalKeyProvider(MASTER)
    first = await provider.generate_data_key(ORG)
    second = await provider.generate_data_key(ORG)
    assert len(first.plaintext) == 32
    assert first.plaintext != second.plaintext
    assert first.wrapped != second.wrapped
    assert first.plaintext not in first.wrapped
    assert first.kek_ref == f"local/keys/org-{ORG}:v1"
    assert await provider.unwrap(ORG, first.wrapped, first.kek_ref) == first.plaintext


async def test_a_wrapped_key_belongs_to_its_organisation_and_master():
    provider = LocalKeyProvider(MASTER)
    key = await provider.generate_data_key(ORG)
    with pytest.raises(KeyProviderError):
        await provider.unwrap(OTHER, key.wrapped, key.kek_ref)
    with pytest.raises(KeyProviderError):
        await provider.unwrap(ORG, key.wrapped, f"local/keys/org-{ORG}:v2")
    with pytest.raises(KeyProviderError):
        await LocalKeyProvider(b"n" * 48).unwrap(ORG, key.wrapped, key.kek_ref)
    tampered = bytes([key.wrapped[0] ^ 1]) + key.wrapped[1:]
    with pytest.raises(KeyProviderError):
        await provider.unwrap(ORG, tampered, key.kek_ref)


def test_a_short_master_key_is_refused():
    with pytest.raises(ValueError, match="32 bytes"):
        LocalKeyProvider(b"short")


def test_the_key_is_not_in_the_repr():
    import asyncio

    key = asyncio.run(LocalKeyProvider(MASTER).generate_data_key(ORG))
    assert base64.b64encode(key.plaintext).decode() not in repr(key)
    assert str(key.plaintext) not in repr(key)


def _fake_openbao(calls: list[tuple[str, dict[str, object], str]]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        calls.append((request.url.path, body, request.headers["X-Vault-Token"]))
        if request.url.path.startswith("/v1/transit/keys/"):
            return httpx.Response(204)
        if "/datakey/plaintext/" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "plaintext": base64.b64encode(b"k" * 32).decode(),
                        "ciphertext": "vault:v3:AAAA",
                    }
                },
            )
        if "/decrypt/" in request.url.path:
            assert body == {"ciphertext": "vault:v3:AAAA"}
            return httpx.Response(
                200, json={"data": {"plaintext": base64.b64encode(b"k" * 32).decode()}}
            )
        return httpx.Response(404)

    return httpx.MockTransport(handle)


async def test_openbao_creates_the_organisation_key_once_then_wraps():
    calls: list[tuple[str, dict[str, object], str]] = []
    client = httpx.AsyncClient(base_url="http://bao", transport=_fake_openbao(calls))
    provider = OpenBaoKeyProvider("http://bao", "tok", client=client)
    key = await provider.generate_data_key(ORG)
    await provider.generate_data_key(ORG)
    assert key.plaintext == b"k" * 32
    assert key.wrapped == b"vault:v3:AAAA"
    assert key.kek_ref == f"transit/keys/org-{ORG}:v3"
    paths = [path for path, _, _ in calls]
    assert paths.count(f"/v1/transit/keys/org-{ORG}") == 1
    assert {token for _, _, token in calls} == {"tok"}
    assert await provider.unwrap(ORG, key.wrapped, key.kek_ref) == b"k" * 32
    with pytest.raises(KeyProviderError):
        await provider.unwrap(OTHER, key.wrapped, key.kek_ref)


async def test_an_openbao_failure_never_leaks_the_answer():
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"errors": ["secret-detail"]})

    client = httpx.AsyncClient(base_url="http://bao", transport=httpx.MockTransport(refuse))
    provider = OpenBaoKeyProvider("http://bao", "tok", client=client)
    with pytest.raises(KeyProviderError) as caught:
        await provider.generate_data_key(ORG)
    assert not re.search("secret-detail|tok", str(caught.value))
