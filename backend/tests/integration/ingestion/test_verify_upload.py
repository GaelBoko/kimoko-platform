"""Verification of a finished upload on real MinIO and PostgreSQL (E3.3c; API-09, SEC-05..09).

The upload row and the transit object are what `POST /uploads/{id}/complete` leaves; the verifier
is what `ingestion.verify_upload` runs. After it: the object is encrypted (raw bytes unreadable,
decryptable with the organisation key), recorded in `file_object`, the upload moves to
`scanning`, the plain transit object is gone. Wrong hash, wrong or forbidden type, unsafe ZIP:
refused and nothing kept.
"""

from __future__ import annotations

import hashlib
import io
import os
import secrets
import zipfile
from collections.abc import AsyncIterator
from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.modules.ingestion.domain.uploads import UploadPurpose
from kimoko.modules.ingestion.repositories import uploads
from kimoko.modules.ingestion.services.verification import UploadVerifier
from kimoko.modules.storage.api import (
    Bucket,
    FileService,
    LocalKeyProvider,
    OrganizationKeys,
    S3ObjectStore,
    ScanState,
    decrypt_stream,
)
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity.test_me_api import ORG_B, _add_organization, _user_id

pytestmark = pytest.mark.docker

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + secrets.token_bytes(200_000)
CANARY = b"canari-e33c-contenu-prive"


@pytest.fixture
async def store(kimoko_minio: KimokoMinio) -> S3ObjectStore:
    return S3ObjectStore(
        endpoint=kimoko_minio.endpoint,
        presign_endpoint=kimoko_minio.endpoint,
        buckets={Bucket(kind): name for kind, name in kimoko_minio.buckets.items()},
        access_key=kimoko_minio.access_key,
        secret_key=kimoko_minio.secret_key,
    )


@pytest.fixture
async def ben(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    main_org: UUID,
) -> UUID:
    await _add_organization(kimoko_postgres_at_head, ORG_B, "org-b", "{}")
    return await _user_id(sessions, "sub-ben")


@pytest.fixture
def keys() -> OrganizationKeys:
    return OrganizationKeys(LocalKeyProvider(os.urandom(48)))


async def _finished_upload(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    user: UUID,
    body: bytes,
    *,
    media_type: str = "image/png",
    purpose: UploadPurpose = UploadPurpose.BLOCK_FILE,
    announced_sha256: str | None = None,
) -> UUID:
    upload_id = new_id()
    key = f"{ORG_B}/uploads/{upload_id}"
    await store.put_stream(Bucket.WORKING, key, _one(body))
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B, user)) as uow:
        await uploads.insert(
            uow.session,
            upload_id=upload_id,
            organization_id=ORG_B,
            purpose=purpose,
            filename="fichier",
            media_type=media_type,
            size_bytes=len(body),
            sha256=announced_sha256 or hashlib.sha256(body).hexdigest(),
            s3_upload_id="done",
            working_key=key,
            part_size=5 * 1024 * 1024,
            expires_at=clock.now() + timedelta(hours=1),
            created_by=user,
        )
        await uploads.mark_completed(uow.session, ORG_B, upload_id, clock.now())
    return upload_id


async def _one(body: bytes) -> AsyncIterator[bytes]:
    yield body


async def _verify(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    keys: OrganizationKeys,
    upload_id: UUID,
) -> ScanState:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:  # a worker: no user
        return await UploadVerifier(store, keys).verify(uow, ORG_B, upload_id)


async def _state(sessions: async_sessionmaker[AsyncSession], upload_id: UUID):
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        record = await uploads.get_for_worker(uow.session, ORG_B, upload_id)
    assert record is not None
    return record


async def test_a_good_upload_is_stored_encrypted_and_recorded(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    keys: OrganizationKeys,
    ben: UUID,
):
    body = PNG + CANARY
    upload_id = await _finished_upload(sessions, store, ben, body)

    assert await _verify(sessions, store, keys, upload_id) is ScanState.SCANNING
    record = await _state(sessions, upload_id)
    assert record.scan_state is ScanState.SCANNING
    assert record.file_id is not None

    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        file = await FileService(store).get(uow, ORG_B, record.file_id)
        dek = await keys.dek(uow, ORG_B)
    assert (file.encryption, file.media_type, file.sha256) == (
        "org_dek",
        "image/png",
        hashlib.sha256(body).hexdigest(),
    )
    assert await store.head(Bucket.WORKING, record.working_key) is None  # no plain text kept

    raw = b"".join([c async for c in store.get_stream(Bucket.WORKING, file.object_key)])
    assert CANARY not in raw  # the bucket holds ciphertext
    assert PNG[20:60] not in raw
    clear = b"".join(
        [
            c
            async for c in decrypt_stream(
                dek,
                store.get_stream(Bucket.WORKING, file.object_key),
                context=f"working/{file.object_key}".encode(),
            )
        ]
    )
    assert clear == body


async def test_a_second_run_changes_nothing(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    keys: OrganizationKeys,
    ben: UUID,
):
    upload_id = await _finished_upload(sessions, store, ben, PNG)
    await _verify(sessions, store, keys, upload_id)
    first = await _state(sessions, upload_id)
    assert await _verify(sessions, store, keys, upload_id) is ScanState.SCANNING
    assert (await _state(sessions, upload_id)).file_id == first.file_id


async def test_a_false_hash_is_refused_and_nothing_is_kept(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    keys: OrganizationKeys,
    ben: UUID,
):
    upload_id = await _finished_upload(sessions, store, ben, PNG, announced_sha256="0" * 64)
    assert await _verify(sessions, store, keys, upload_id) is ScanState.HASH_MISMATCH
    record = await _state(sessions, upload_id)
    assert record.file_id is None
    assert await store.head(Bucket.WORKING, record.working_key) is None


@pytest.mark.parametrize(
    ("body", "announced", "purpose"),
    [
        (b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>", "image/png", None),
        (b"<html><script>alert(1)</script></html>", "image/png", None),
        (b"MZ\x90\x00" + bytes(300), "application/pdf", None),  # an executable renamed
        (PNG, "application/pdf", None),  # a PNG announced as a PDF
        (b"%PDF-1.7\n" + bytes(300), "image/png", None),
    ],
)
async def test_a_forbidden_or_falsified_type_is_refused(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    keys: OrganizationKeys,
    ben: UUID,
    body: bytes,
    announced: str,
    purpose: None,
):
    upload_id = await _finished_upload(sessions, store, ben, body, media_type=announced)
    assert await _verify(sessions, store, keys, upload_id) is ScanState.REJECTED_TYPE
    record = await _state(sessions, upload_id)
    assert record.file_id is None
    assert await store.head(Bucket.WORKING, record.working_key) is None


def _zip(entries: dict[str, bytes], *, compress: int = zipfile.ZIP_DEFLATED) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compress) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


async def test_a_zip_of_images_is_accepted(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    keys: OrganizationKeys,
    ben: UUID,
):
    body = _zip({"a.png": PNG, "dir/b.png": PNG})
    upload_id = await _finished_upload(
        sessions, store, ben, body, media_type="application/zip", purpose=UploadPurpose.IMPORT
    )
    assert await _verify(sessions, store, keys, upload_id) is ScanState.SCANNING


@pytest.mark.parametrize(
    "entries",
    [
        {"../evil.png": PNG},  # path traversal
        {"/abs.png": PNG},
        {"notes.txt": b"hello"},  # not an image
        {"inner.zip": b"PK"},  # nested archive
        {"bomb.png": bytes(60_000_000)},  # ratio far above 100
    ],
)
async def test_an_unsafe_zip_is_refused(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    keys: OrganizationKeys,
    ben: UUID,
    entries: dict[str, bytes],
):
    upload_id = await _finished_upload(
        sessions,
        store,
        ben,
        _zip(entries),
        media_type="application/zip",
        purpose=UploadPurpose.IMPORT,
    )
    assert await _verify(sessions, store, keys, upload_id) is ScanState.REJECTED_TYPE
    assert (await _state(sessions, upload_id)).file_id is None
