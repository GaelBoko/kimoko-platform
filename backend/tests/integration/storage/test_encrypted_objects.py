"""Key providers and the envelope against real OpenBao and MinIO (E3.2; SEC-05)."""

from __future__ import annotations

import hashlib
import os
from collections.abc import AsyncIterator
from uuid import UUID

import pytest

from kimoko.modules.storage.domain.envelope import decrypt_stream, encrypt_stream
from kimoko.modules.storage.domain.keys import Bucket
from kimoko.modules.storage.domain.keys_provider import KeyProvider, KeyProviderError
from kimoko.modules.storage.providers.local_keys import LocalKeyProvider
from kimoko.modules.storage.providers.openbao_keys import OpenBaoKeyProvider
from kimoko.modules.storage.providers.s3 import S3ObjectStore
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.openbao import KimokoOpenBao

pytestmark = pytest.mark.docker

ORG = UUID("0193a1b2-0000-7000-8000-000000000f41")
OTHER = UUID("0193a1b2-0000-7000-8000-000000000f42")


async def test_openbao_wraps_per_organisation_and_versions_the_kek(kimoko_openbao: KimokoOpenBao):
    provider = OpenBaoKeyProvider(kimoko_openbao.address, kimoko_openbao.token)
    key = await provider.generate_data_key(ORG)
    assert len(key.plaintext) == 32
    assert key.kek_ref == f"transit/keys/org-{ORG}:v1"
    assert key.plaintext not in key.wrapped
    assert await provider.unwrap(ORG, key.wrapped, key.kek_ref) == key.plaintext
    other = await provider.generate_data_key(OTHER)
    assert other.plaintext != key.plaintext
    # Another organisation's KEK cannot open it (the reference names the wrong key).
    with pytest.raises(KeyProviderError):
        await provider.unwrap(OTHER, key.wrapped, key.kek_ref)
    await provider.aclose()


async def test_a_bad_token_is_a_provider_error(kimoko_openbao: KimokoOpenBao):
    provider = OpenBaoKeyProvider(kimoko_openbao.address, "not-the-token")
    with pytest.raises(KeyProviderError):
        await provider.generate_data_key(ORG)
    await provider.aclose()


async def _chunks(data: bytes) -> AsyncIterator[bytes]:
    for start in range(0, len(data), 100_000):
        yield data[start : start + 100_000]


@pytest.mark.parametrize("which", ["local", "openbao"])
async def test_an_encrypted_object_is_unreadable_raw_and_readable_with_its_key(
    which: str, kimoko_minio: KimokoMinio, kimoko_openbao: KimokoOpenBao
):
    provider: KeyProvider = (
        LocalKeyProvider(os.urandom(48))
        if which == "local"
        else OpenBaoKeyProvider(kimoko_openbao.address, kimoko_openbao.token)
    )
    store = S3ObjectStore(
        endpoint=kimoko_minio.endpoint,
        presign_endpoint=kimoko_minio.endpoint,
        buckets={Bucket(kind): name for kind, name in kimoko_minio.buckets.items()},
        access_key=kimoko_minio.access_key,
        secret_key=kimoko_minio.secret_key,
    )
    clear = b"PRIVATE-PAGE-TEXT " * 20_000  # several 64 KiB segments
    key = f"{ORG}/enc/{which}.bin"
    data_key = await provider.generate_data_key(ORG)
    context = f"working/{key}".encode()
    await store.put_stream(
        Bucket.WORKING, key, encrypt_stream(data_key.plaintext, _chunks(clear), context=context)
    )
    raw = kimoko_minio.client().get_object(Bucket=kimoko_minio.buckets["working"], Key=key)
    raw_bytes = raw["Body"].read()
    assert b"PRIVATE-PAGE-TEXT" not in raw_bytes  # SEC: the raw bucket holds encrypted bytes
    dek = await provider.unwrap(ORG, data_key.wrapped, data_key.kek_ref)
    opened = b"".join(
        [
            c
            async for c in decrypt_stream(
                dek, store.get_stream(Bucket.WORKING, key), context=context
            )
        ]
    )
    assert hashlib.sha256(opened).digest() == hashlib.sha256(clear).digest()
