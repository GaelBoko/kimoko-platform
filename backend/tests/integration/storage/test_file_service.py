"""`FileService` with a real database and MinIO (E3.1b; R4, INV-5)."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.storage.api import Bucket, FileRole, FileService, ScanState, content_key
from kimoko.modules.storage.providers.s3 import S3ObjectStore
from tests.fixtures.identity import owner_connection
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

ORG = UUID("0193a1b2-0000-7000-8000-000000000f21")
OTHER = UUID("0193a1b2-0000-7000-8000-000000000f22")
DATA = b"a page of text"
SHA = hashlib.sha256(DATA).hexdigest()
KEY = content_key(ORG, role=FileRole.BLOCK_FILE, sha256=SHA, extension="txt")


async def _chunks() -> AsyncIterator[bytes]:
    yield DATA


@pytest.fixture
async def service(
    kimoko_postgres_at_head: KimokoPostgres, kimoko_minio: KimokoMinio
) -> FileService:
    owner = await owner_connection(kimoko_postgres_at_head)
    try:
        for org, slug in ((ORG, "svc-a"), (OTHER, "svc-b")):
            await owner.execute(
                "INSERT INTO app.organization (id, slug, name, hosting_country)"
                " VALUES ($1, $2, $2, 'CG') ON CONFLICT DO NOTHING",
                org,
                slug,
            )
    finally:
        await owner.close()
    store = S3ObjectStore(
        endpoint=kimoko_minio.endpoint,
        presign_endpoint=kimoko_minio.endpoint,
        buckets={Bucket(kind): name for kind, name in kimoko_minio.buckets.items()},
        access_key=kimoko_minio.access_key,
        secret_key=kimoko_minio.secret_key,
    )
    await store.put_stream(Bucket.WORKING, KEY, _chunks(), overwrite=True)
    return FileService(store)


async def _record(
    service: FileService, sessions: async_sessionmaker[AsyncSession], **overrides: object
):
    args = {
        "bucket": Bucket.WORKING,
        "key": KEY,
        "role": FileRole.BLOCK_FILE,
        "media_type": "text/plain",
        "size_bytes": len(DATA),
        "sha256": SHA,
        "encryption": "none",
        "created_by": None,
    } | overrides
    async with UnitOfWork(sessions, DbScope.for_organization(ORG, None)) as uow:
        return await service.record(uow, ORG, **args)  # type: ignore[arg-type]


async def test_a_stored_object_is_recorded_once(
    service: FileService, sessions: async_sessionmaker[AsyncSession]
):
    first = await _record(service, sessions)
    again = await _record(service, sessions)
    assert first.id == again.id
    assert (first.scan_state, first.size_bytes, first.sha256) == (
        ScanState.PENDING,
        len(DATA),
        SHA,
    )


async def test_a_missing_or_resized_object_is_not_recorded(
    service: FileService, sessions: async_sessionmaker[AsyncSession]
):
    for overrides in ({"key": KEY + "x"}, {"size_bytes": len(DATA) + 1}):
        with pytest.raises(KimokoError) as caught:
            await _record(service, sessions, **overrides)
        assert caught.value.code is ErrorCode.UPLOAD_INCOMPLETE


async def test_another_organisation_does_not_see_the_record(
    service: FileService, sessions: async_sessionmaker[AsyncSession]
):
    record = await _record(service, sessions)
    async with UnitOfWork(sessions, DbScope.for_organization(OTHER, None)) as uow:
        with pytest.raises(KimokoError) as caught:
            await service.get(uow, OTHER, record.id)
    assert caught.value.code is ErrorCode.NOT_FOUND
