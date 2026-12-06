"""Targeted integrity check on real MinIO and PostgreSQL (E3.6; DB-06, INV-1/6).

A stored, encrypted object is intact; flip a byte, cut it, delete it: each is reported with its
outcome, recorded in the append-only `fixity_check`, journaled, and (for the three real failures)
announced by `FixityFailed`. A store that cannot be reached is an `error`, not a verdict.
"""

from __future__ import annotations

import hashlib
import os
import secrets
from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.storage.api import (
    Bucket,
    FileRole,
    FileService,
    FixityService,
    LocalKeyProvider,
    OrganizationKeys,
    S3ObjectStore,
    content_key,
    encrypt_stream,
    encrypted_size,
    object_context,
)
from tests.fixtures.identity import owner_connection
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import set_scope

pytestmark = pytest.mark.docker

ORG = UUID("0193a1b2-0000-7000-8000-000000000e61")
ACTOR = AuditActor.system_actor("system:test-fixity")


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
async def keys(kimoko_postgres_at_head: KimokoPostgres) -> OrganizationKeys:
    owner = await owner_connection(kimoko_postgres_at_head)
    try:
        await owner.execute(
            "INSERT INTO app.organization (id, slug, name, hosting_country)"
            " VALUES ($1, 'fixity-a', 'fixity-a', 'CG') ON CONFLICT DO NOTHING",
            ORG,
        )
        await owner.execute("TRUNCATE app.organization_key")
    finally:
        await owner.close()
    return OrganizationKeys(LocalKeyProvider(os.urandom(48)))


async def _bytes(chunk: bytes) -> AsyncIterator[bytes]:
    yield chunk


async def _stored_file(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    keys: OrganizationKeys,
    clear: bytes,
    *,
    encryption: str = "org_dek",
) -> UUID:
    sha = hashlib.sha256(clear).hexdigest()
    key = content_key(ORG, role=FileRole.BLOCK_FILE, sha256=sha, extension="bin")
    async with UnitOfWork(sessions, DbScope.for_organization(ORG)) as uow:
        if encryption == "org_dek":
            dek = await keys.dek(uow, ORG)
            body = encrypt_stream(
                dek, _bytes(clear), context=object_context(Bucket.WORKING, key), segment_size=4096
            )
            size = encrypted_size(len(clear), 4096)
        else:
            body, size = _bytes(clear), len(clear)
        await store.put_stream(Bucket.WORKING, key, body)
        record = await FileService(store).record(
            uow,
            ORG,
            bucket=Bucket.WORKING,
            key=key,
            role=FileRole.BLOCK_FILE,
            media_type="application/octet-stream",
            size_bytes=size,
            sha256=sha,
            encryption=encryption,
            created_by=None,
        )
    return record.id


async def _check(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    keys: OrganizationKeys,
    file_id: UUID,
):
    async with UnitOfWork(sessions, DbScope.for_organization(ORG)) as uow:
        return await FixityService(store, keys).check(uow, ACTOR, ORG, file_id)


async def _object_key(
    sessions: async_sessionmaker[AsyncSession], store: S3ObjectStore, file_id: UUID
) -> str:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG)) as uow:
        return (await FileService(store).get(uow, ORG, file_id)).object_key


async def _rewrite(store: S3ObjectStore, key: str, content: bytes) -> None:
    await store.put_stream(Bucket.WORKING, key, _bytes(content), overwrite=True)


async def _raw(store: S3ObjectStore, key: str) -> bytes:
    return b"".join([c async for c in store.get_stream(Bucket.WORKING, key)])


async def test_an_intact_encrypted_object_is_ok(sessions, store, keys):  # type: ignore[no-untyped-def]
    clear = secrets.token_bytes(20_000)
    file_id = await _stored_file(sessions, store, keys, clear)
    result = await _check(sessions, store, keys, file_id)
    assert (result.outcome, result.observed_sha256) == ("ok", hashlib.sha256(clear).hexdigest())


async def test_an_unencrypted_object_is_hashed_as_is(sessions, store, keys):  # type: ignore[no-untyped-def]
    file_id = await _stored_file(sessions, store, keys, secrets.token_bytes(500), encryption="none")
    assert (await _check(sessions, store, keys, file_id)).ok


async def test_a_flipped_byte_is_unreadable(sessions, store, keys):  # type: ignore[no-untyped-def]
    file_id = await _stored_file(sessions, store, keys, secrets.token_bytes(20_000))
    key = await _object_key(sessions, store, file_id)
    raw = bytearray(await _raw(store, key))
    raw[len(raw) // 2] ^= 0x01
    await _rewrite(store, key, bytes(raw))
    assert (await _check(sessions, store, keys, file_id)).outcome == "unreadable"


async def test_a_truncated_object_is_unreadable(sessions, store, keys):  # type: ignore[no-untyped-def]
    file_id = await _stored_file(sessions, store, keys, secrets.token_bytes(20_000))
    key = await _object_key(sessions, store, file_id)
    await _rewrite(store, key, (await _raw(store, key))[:-100])
    assert (await _check(sessions, store, keys, file_id)).outcome == "unreadable"


async def test_an_unencrypted_object_with_other_content_is_a_mismatch(sessions, store, keys):  # type: ignore[no-untyped-def]
    clear = secrets.token_bytes(500)
    file_id = await _stored_file(sessions, store, keys, clear, encryption="none")
    key = await _object_key(sessions, store, file_id)
    await _rewrite(store, key, secrets.token_bytes(500))
    result = await _check(sessions, store, keys, file_id)
    assert result.outcome == "mismatch"
    assert result.observed_sha256 != hashlib.sha256(clear).hexdigest()


async def test_a_deleted_object_is_missing(sessions, store, keys):  # type: ignore[no-untyped-def]
    file_id = await _stored_file(sessions, store, keys, secrets.token_bytes(1000))
    await store.delete(Bucket.WORKING, await _object_key(sessions, store, file_id))
    assert (await _check(sessions, store, keys, file_id)).outcome == "missing"


async def test_checks_are_recorded_journaled_and_announced(  # type: ignore[no-untyped-def]
    sessions, store, keys, kimoko_postgres_at_head
):
    good = await _stored_file(sessions, store, keys, secrets.token_bytes(1000))
    bad = await _stored_file(sessions, store, keys, secrets.token_bytes(1001))
    await store.delete(Bucket.WORKING, await _object_key(sessions, store, bad))
    await _check(sessions, store, keys, good)
    await _check(sessions, store, keys, bad)

    owner = await owner_connection(kimoko_postgres_at_head)
    try:
        async with owner.transaction():
            await set_scope(owner, org=ORG)
            rows = await owner.fetch(
                "SELECT file_object_id, outcome, copy_location FROM app.fixity_check"
            )
            journal = await owner.fetch(
                "SELECT operation, details::text AS d FROM app.audit_log"
                " WHERE operation LIKE 'FIXITY%' ORDER BY seq"
            )
            events = await owner.fetch(
                "SELECT aggregate_id FROM app.outbox_event WHERE event_type = 'FixityFailed'"
            )
    finally:
        await owner.close()
    assert {(r["file_object_id"], r["outcome"]) for r in rows} == {(good, "ok"), (bad, "missing")}
    assert {r["copy_location"] for r in rows} == {"primary"}
    assert [j["operation"] for j in journal] == ["FIXITY_CHECKED", "FIXITY_FAILED"]
    assert all("sha" not in j["d"] and "key" not in j["d"] for j in journal)  # ids and codes only
    assert [e["aggregate_id"] for e in events] == [bad]


async def test_an_unreachable_store_is_an_error_not_a_verdict(  # type: ignore[no-untyped-def]
    sessions, store, keys, kimoko_postgres_at_head
):
    file_id = await _stored_file(sessions, store, keys, secrets.token_bytes(1000))

    class Broken(S3ObjectStore):
        async def head(self, bucket, key):  # type: ignore[no-untyped-def,override]
            raise OSError("down")

    broken = Broken(
        endpoint="http://127.0.0.1:1",
        presign_endpoint="http://127.0.0.1:1",
        buckets=dict.fromkeys(Bucket, "x"),
        access_key="a",
        secret_key="b",
    )
    result = await _check(sessions, broken, keys, file_id)
    assert result.outcome == "error"
    owner = await owner_connection(kimoko_postgres_at_head)
    try:
        async with owner.transaction():
            await set_scope(owner, org=ORG)
            events = await owner.fetchval(
                "SELECT count(*) FROM app.outbox_event WHERE event_type = 'FixityFailed'"
            )
    finally:
        await owner.close()
    assert events == 0  # not an alarm about the object


async def test_the_table_is_append_only_and_isolated(  # type: ignore[no-untyped-def]
    sessions, store, keys, kimoko_postgres_at_head
):
    file_id = await _stored_file(sessions, store, keys, secrets.token_bytes(100))
    await _check(sessions, store, keys, file_id)
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    try:
        async with conn.transaction():
            await set_scope(conn, org=ORG)
            assert await conn.fetchval("SELECT count(*) FROM app.fixity_check") == 1
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await conn.execute("UPDATE app.fixity_check SET outcome = 'ok'")
        async with conn.transaction():
            await set_scope(conn, org=ORG)
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await conn.execute("DELETE FROM app.fixity_check")
        async with conn.transaction():
            await set_scope(conn, org=UUID(int=1))  # another organisation: nothing visible
            assert await conn.fetchval("SELECT count(*) FROM app.fixity_check") == 0
    finally:
        await conn.close()
    owner = await owner_connection(kimoko_postgres_at_head)
    try:
        async with owner.transaction():
            await set_scope(owner, org=ORG)
            with pytest.raises(asyncpg.RaiseError, match="append_only"):
                await owner.execute("DELETE FROM app.fixity_check")  # the owner too (INV-6)
    finally:
        await owner.close()
