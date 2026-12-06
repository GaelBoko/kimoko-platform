"""`S3ObjectStore` on a real MinIO (E3.1b; INV-1, DEP-11, SEC-10)."""

from __future__ import annotations

import asyncio
import hashlib
import urllib.request
from collections.abc import AsyncIterator
from datetime import timedelta

import httpx
import pytest

from kimoko.core import clock
from kimoko.modules.storage.domain.keys import Bucket
from kimoko.modules.storage.domain.object_store import ObjectExistsError, ObjectNotFoundError
from kimoko.modules.storage.providers.s3 import PART_SIZE, S3ObjectStore
from tests.fixtures.minio import KimokoMinio

pytestmark = pytest.mark.docker


@pytest.fixture
def store(kimoko_minio: KimokoMinio) -> S3ObjectStore:
    return S3ObjectStore(
        endpoint=kimoko_minio.endpoint,
        presign_endpoint=kimoko_minio.endpoint,
        buckets={Bucket(kind): name for kind, name in kimoko_minio.buckets.items()},
        access_key=kimoko_minio.access_key,
        secret_key=kimoko_minio.secret_key,
    )


async def chunks(*parts: bytes) -> AsyncIterator[bytes]:
    for part in parts:
        yield part


async def read(store: S3ObjectStore, bucket: Bucket, key: str, **kwargs: int) -> bytes:
    return b"".join([chunk async for chunk in store.get_stream(bucket, key, **kwargs)])


async def test_a_small_object_round_trips(store: S3ObjectStore):
    size = await store.put_stream(
        Bucket.WORKING, "t/small", chunks(b"hello ", b"world"), content_type="text/plain"
    )
    assert size == 11
    info = await store.head(Bucket.WORKING, "t/small")
    assert info is not None
    assert (info.size_bytes, info.content_type) == (11, "text/plain")
    assert await read(store, Bucket.WORKING, "t/small") == b"hello world"
    assert await read(store, Bucket.WORKING, "t/small", start=6, end=8) == b"wor"


async def test_a_large_object_goes_multipart_and_keeps_its_hash(store: S3ObjectStore):
    payload = bytes(range(256)) * ((PART_SIZE * 2 + 12345) // 256)
    size = await store.put_stream(
        Bucket.DERIVATIVES,
        "t/large",
        chunks(*(payload[i : i + 3_000_000] for i in range(0, len(payload), 3_000_000))),
    )
    assert size == len(payload)
    stored = await read(store, Bucket.DERIVATIVES, "t/large")
    assert hashlib.sha256(stored).digest() == hashlib.sha256(payload).digest()


async def test_a_write_once_key_is_not_overwritten(store: S3ObjectStore):
    await store.put_stream(Bucket.WORKING, "t/once", chunks(b"first"))
    with pytest.raises(ObjectExistsError):
        await store.put_stream(Bucket.WORKING, "t/once", chunks(b"second"))
    assert await read(store, Bucket.WORKING, "t/once") == b"first"
    await store.put_stream(Bucket.WORKING, "t/once", chunks(b"third"), overwrite=True)
    assert await read(store, Bucket.WORKING, "t/once") == b"third"


async def test_missing_objects(store: S3ObjectStore):
    assert await store.head(Bucket.WORKING, "t/absent") is None
    with pytest.raises(ObjectNotFoundError):
        await read(store, Bucket.WORKING, "t/absent")


async def test_copy_and_delete_in_working_buckets(store: S3ObjectStore):
    await store.put_stream(Bucket.WORKING, "t/src", chunks(b"data"))
    await store.copy(Bucket.WORKING, "t/src", Bucket.DERIVATIVES, "t/dst")
    assert await read(store, Bucket.DERIVATIVES, "t/dst") == b"data"
    await store.delete(Bucket.WORKING, "t/src")
    assert await store.head(Bucket.WORKING, "t/src") is None


async def test_the_archive_is_locked_and_never_deleted(store: S3ObjectStore):
    until = clock.now() + timedelta(days=365 * 100)
    await store.put_stream(Bucket.ARCHIVE, "t/locked", chunks(b"sealed"), retain_until=until)
    info = await store.head(Bucket.ARCHIVE, "t/locked")
    assert info is not None
    assert info.retain_until is not None
    assert abs(info.retain_until - until) < timedelta(seconds=2)
    with pytest.raises(PermissionError):
        await store.delete(Bucket.ARCHIVE, "t/locked")
    with pytest.raises(ObjectExistsError):
        await store.put_stream(Bucket.ARCHIVE, "t/locked", chunks(b"other"), overwrite=False)


async def test_retention_can_be_set_after_the_write(store: S3ObjectStore):
    await store.put_stream(Bucket.ARCHIVE, "t/later", chunks(b"x"))
    until = clock.now() + timedelta(days=30)
    await store.set_retention(Bucket.ARCHIVE, "t/later", until)
    info = await store.head(Bucket.ARCHIVE, "t/later")
    assert info is not None
    assert info.retain_until is not None


async def test_a_presigned_url_serves_the_object_as_an_attachment(store: S3ObjectStore):
    await store.put_stream(
        Bucket.WORKING, "t/signed", chunks(b"<b>x</b>"), content_type="text/html"
    )
    url = await store.presign_get(
        Bucket.WORKING,
        "t/signed",
        filename='we"ird\nname é.html',
        content_type="application/octet-stream",
    )

    def fetch() -> tuple[bytes, str, str]:
        with urllib.request.urlopen(url) as response:  # noqa: S310 - local test container
            return (
                response.read(),
                response.headers["Content-Disposition"],
                response.headers["Content-Type"],
            )

    body, disposition, media_type = await asyncio.to_thread(fetch)
    if True:
        assert body == b"<b>x</b>"
        assert disposition.startswith("attachment; filename=")
        assert '"' not in disposition.split("filename=")[1].strip('"')
        assert media_type == "application/octet-stream"


async def test_a_multipart_upload_by_presigned_parts(store: S3ObjectStore):
    five_mib = 5 * 1024 * 1024
    upload_id = await store.create_multipart(Bucket.WORKING, "t/multi")
    payloads = {1: b"a" * five_mib, 2: b"b" * 1234}

    async with httpx.AsyncClient() as browser:
        for number, body in payloads.items():
            url = await store.presign_part(
                Bucket.WORKING, "t/multi", upload_id, number, expires=timedelta(minutes=5)
            )
            assert (await browser.put(url, content=body)).status_code == 200
    held = await store.list_parts(Bucket.WORKING, "t/multi", upload_id)
    assert [(p.part_number, p.size_bytes) for p in held] == [(1, five_mib), (2, 1234)]
    await store.complete_multipart(Bucket.WORKING, "t/multi", upload_id, held)
    assert await read(store, Bucket.WORKING, "t/multi") == payloads[1] + payloads[2]


async def test_an_aborted_multipart_upload_leaves_no_object(store: S3ObjectStore):
    upload_id = await store.create_multipart(Bucket.WORKING, "t/aborted")
    await store.abort_multipart(Bucket.WORKING, "t/aborted", upload_id)
    assert await store.head(Bucket.WORKING, "t/aborted") is None
