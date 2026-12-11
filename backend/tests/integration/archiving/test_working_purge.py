"""`storage.working_purge` against a real database under RLS and a real MinIO (E5.7b; ADR 0038).
Time is moved forward with `core.clock`: the records keep their real dates."""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from datetime import timedelta
from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.db import DbScope, UnitOfWork, create_engine, session_factory
from kimoko.core.errors import KimokoError
from kimoko.core.ids import new_id
from kimoko.modules.ingestion.api import WorkingFileUse
from kimoko.modules.storage.api import (
    Bucket,
    FileRole,
    FileService,
    S3ObjectStore,
    WorkingPurge,
    encrypted_size,
    hold_file,
)
from tests.fixtures.archive_api import ArchiveEnv
from tests.fixtures.minio import KimokoMinio
from tests.integration.documents.test_blocks_api import _call, _draft, _file, _text
from tests.integration.documents.test_consents_api import _record
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _page
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker

A_DAY = timedelta(hours=25)
A_WEEK = timedelta(days=8)


@pytest.fixture
def store(kimoko_minio: KimokoMinio) -> S3ObjectStore:
    return S3ObjectStore(
        endpoint=kimoko_minio.endpoint,
        presign_endpoint=kimoko_minio.endpoint,
        buckets={Bucket(kind): name for kind, name in kimoko_minio.buckets.items()},
        access_key=kimoko_minio.access_key,
        secret_key=kimoko_minio.secret_key,
    )


@pytest.fixture
async def app_sessions(archive_env: ArchiveEnv) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    pg = archive_env.pg
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=4,
    )
    try:
        yield session_factory(engine)
    finally:
        await engine.dispose()


@contextmanager
def _later(delay: timedelta) -> Iterator[None]:
    with clock.use_clock(clock.FrozenClock(clock.now() + delay)):
        yield


async def _purge(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    after: timedelta,
    **options: int,
) -> int:
    with _later(after):
        return await WorkingPurge(sessions, store, WorkingFileUse(), **options).run([ORG_B])


async def _one_byte() -> AsyncIterator[bytes]:
    yield b"x"


async def _stored(
    env: ArchiveEnv, store: S3ObjectStore, user: UUID, *, role: str = "block_file"
) -> str:
    """A file as ingestion leaves it, with its object in `working`."""
    file_id = await _file(env.pg, user, role=role)
    await store.put_stream(Bucket.WORKING, f"{ORG_B}/{file_id}", _one_byte())
    return file_id


async def _exists(store: S3ObjectStore, file_id: str) -> bool:
    return await store.head(Bucket.WORKING, f"{ORG_B}/{file_id}") is not None


async def _purged(env: ArchiveEnv) -> set[str]:
    rows = await env.rows("SELECT id FROM app.file_object WHERE purged_at IS NOT NULL")
    return {str(r["id"]) for r in rows}


async def test_only_what_nothing_needs_is_purged_once_old_enough(
    archive_env: ArchiveEnv,
    people: dict[str, UUID],
    app_sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
):
    env, ben = archive_env, people["sub-ben"]
    unused = await _stored(env, store, ben)
    attached = await _stored(env, store, ben)
    proof = await _stored(env, store, ben, role="consent_proof")
    resent = await _stored(env, store, ben)
    await _owner_sql(
        env.pg, ORG_B,
        "UPDATE app.upload SET completed_at = now() + interval '7 days' WHERE file_id = $1",
        UUID(resent),
    )  # fmt: skip
    _, page, _ = await _draft(env.client, {"type": "image", "file_id": attached})
    recorded = await _record(
        env.client,
        page_id=page["id"],
        subject_kind="community",
        consent_type="community_fpic",
        proof_file_id=proof,
    )
    assert recorded.status_code == 201, recorded.text

    assert await _purge(app_sessions, store, A_DAY) == 0  # a week for these roles
    assert await _purge(app_sessions, store, A_WEEK) == 1

    assert await _purged(env) == {unused}
    assert not await _exists(store, unused)
    for kept in (attached, proof, resent):
        assert await _exists(store, kept)
    journal = await env.rows(
        "SELECT object_id, details::text AS details FROM app.audit_log"
        " WHERE operation = 'WORKING_FILE_PURGED' AND actor_system = 'system:working_purge'"
    )
    assert [(str(r["object_id"]), r["details"]) for r in journal] == [
        (unused, '{"role": "block_file"}')
    ]
    assert await _purge(app_sessions, store, A_WEEK) == 0  # once is enough


async def test_the_preview_of_an_archived_page_goes_after_a_day_and_the_archive_stays(
    archive_env: ArchiveEnv,
    people: dict[str, UUID],
    app_sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
):
    env = archive_env
    _, page = await env.seal_one()
    (preview,) = await env.rows(
        "SELECT object_key FROM app.file_object"
        " WHERE bucket = 'working' AND role = 'archival_rendition'"
    )
    assert await _purge(app_sessions, store, timedelta(hours=1)) == 0
    assert await _purge(app_sessions, store, A_DAY) == 1
    assert await store.head(Bucket.WORKING, preview["object_key"]) is None
    archived = await env.rows("SELECT object_key FROM app.file_object WHERE bucket = 'archive'")
    assert archived
    for row in archived:
        assert await store.head(Bucket.ARCHIVE, row["object_key"]) is not None
    assert (await _page(env.client, page)).status_code == 200


async def test_a_purged_file_is_not_attached_until_its_content_is_stored_again(
    archive_env: ArchiveEnv,
    people: dict[str, UUID],
    app_sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
):
    env = archive_env
    file_id = await _stored(env, store, people["sub-ben"])
    assert await _purge(app_sessions, store, A_WEEK) == 1
    _, page, etag = await _draft(env.client, _text("Récit"))
    body = {"type": "image", "file_id": file_id}
    refused = await _call(env.client, "POST", f"/pages/{page['id']}/blocks", etag, body=body)
    assert refused.status_code == 422, refused.text
    assert refused.json()["errors"][0]["code"] == "UNKNOWN_FILE"

    (row,) = await env.rows("SELECT sha256 FROM app.file_object WHERE id = $1", UUID(file_id))
    await store.put_stream(Bucket.WORKING, f"{ORG_B}/{file_id}", _bytes(encrypted_size(1000)))
    async with UnitOfWork(app_sessions, DbScope.for_organization(ORG_B)) as uow:
        again = await FileService(store).record(
            uow,
            ORG_B,
            bucket=Bucket.WORKING,
            key=f"{ORG_B}/{file_id}",
            role=FileRole.BLOCK_FILE,
            media_type="image/png",
            size_bytes=encrypted_size(1000),
            sha256=row["sha256"],
            encryption="org_dek",
            created_by=people["sub-ben"],
        )
    assert (str(again.id), again.purged_at) == (file_id, None)
    attached = await _call(env.client, "POST", f"/pages/{page['id']}/blocks", etag, body=body)
    assert attached.status_code == 201, attached.text


async def _bytes(size: int) -> AsyncIterator[bytes]:
    yield secrets.token_bytes(size)


async def test_the_purge_waits_for_an_attachment_under_way_and_then_keeps_the_file(
    archive_env: ArchiveEnv,
    people: dict[str, UUID],
    app_sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
):
    env = archive_env
    file_id = await _stored(env, store, people["sub-ben"])
    _, page, _ = await _draft(env.client, _text("Récit"))

    async with UnitOfWork(app_sessions, DbScope.for_organization(ORG_B)) as uow:
        assert await hold_file(uow, ORG_B, UUID(file_id)) is not None
        purge = asyncio.create_task(_purge(app_sessions, store, A_WEEK))
        done, _pending = await asyncio.wait({purge}, timeout=1)
        assert not done  # blocked on the lock of the file
        await uow.session.execute(
            text(
                "INSERT INTO app.block (id, organization_id, page_id, position, type, file_id)"
                " VALUES (:id, :org, :page, 2, 'image', :file)"
            ),
            {"id": new_id(), "org": ORG_B, "page": UUID(page["id"]), "file": UUID(file_id)},
        )

    assert await purge == 0
    assert await _exists(store, file_id)


async def test_the_database_refuses_to_purge_a_file_in_use(
    archive_env: ArchiveEnv,
    people: dict[str, UUID],
    app_sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
):
    env = archive_env
    file_id = await _stored(env, store, people["sub-ben"])
    await _draft(env.client, {"type": "image", "file_id": file_id})
    with pytest.raises(KimokoError) as refused:
        async with UnitOfWork(app_sessions, DbScope.for_organization(ORG_B)) as uow:
            await uow.session.execute(
                text("UPDATE app.file_object SET purged_at = now() WHERE id = :id"),
                {"id": UUID(file_id)},
            )
    assert "file_in_use" in str(refused.value.__cause__)


async def test_a_run_removes_no_more_than_its_limit(
    archive_env: ArchiveEnv,
    people: dict[str, UUID],
    app_sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
):
    for _ in range(3):
        await _stored(archive_env, store, people["sub-ben"])
    assert await _purge(app_sessions, store, A_WEEK, limit=2) == 2
    assert await _purge(app_sessions, store, A_WEEK, limit=2) == 1
