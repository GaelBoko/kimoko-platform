"""`storage.orphan_sweep` against a real MinIO set up by `infra/minio/init.sh`, so with the real
policy of `svc-orphan-sweeper`, and a real database under RLS (E5.7a; INV-1, ADR 0028, 0037).

Its buckets are its own: the init script gives the archive its default retention of 100 years.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import ClientError
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.db import DbScope, UnitOfWork, create_engine, session_factory
from kimoko.core.ids import new_id
from kimoko.modules.storage.api import (
    Bucket,
    FileRole,
    FileService,
    OrphanSweep,
    S3ArchiveSweeper,
    S3ObjectStore,
    TooManyOrphansError,
    content_key,
)
from tests.fixtures.identity import owner_connection
from tests.fixtures.minio import MINIO_IMAGE, KimokoMinio
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity.test_me_api import _add_organization

pytestmark = pytest.mark.docker

REPO = Path(__file__).resolve().parents[4]
ARCHIVE = "t-sweep-archive"
LATER = timedelta(hours=25)


@dataclass(frozen=True)
class Accounts:
    minio: KimokoMinio
    keys: dict[str, tuple[str, str]]  # account -> (access key, secret key)

    def client(self, account: str):  # type: ignore[no-untyped-def]
        access, secret = self.keys[account]
        return boto3.client(
            "s3",
            endpoint_url=self.minio.endpoint,
            aws_access_key_id=access,
            aws_secret_access_key=secret,
            region_name="us-east-1",
            config=Config(s3={"addressing_style": "path"}),
        )


@pytest.fixture(scope="module")
def accounts(kimoko_minio: KimokoMinio, tmp_path_factory: pytest.TempPathFactory) -> Accounts:
    import docker

    directory = tmp_path_factory.mktemp("minio-secrets")
    keys: dict[str, tuple[str, str]] = {}
    for account, name in (
        ("private", "s3_private"),
        ("public-writer", "s3_public_writer"),
        ("public-reader", "s3_public_reader"),
        ("sweeper", "s3_orphan_sweeper"),
    ):
        keys[account] = (f"sweep-{secrets.token_hex(6)}", secrets.token_hex(20))
        (directory / f"{name}_access_key").write_text(keys[account][0])
        (directory / f"{name}_secret_key").write_text(keys[account][1])
    (directory / "minio_root_user").write_text(kimoko_minio.access_key)
    (directory / "minio_root_password").write_text(kimoko_minio.secret_key)
    keys["root"] = (kimoko_minio.access_key, kimoko_minio.secret_key)
    mounts = {
        directory: "/run/secrets",
        REPO / "infra" / "minio" / "init.sh": "/opt/kimoko/init.sh",
        REPO / "infra" / "minio" / "policies": "/opt/kimoko/policies",
    }
    docker.from_env().containers.run(
        MINIO_IMAGE,
        entrypoint=["/bin/bash", "/opt/kimoko/init.sh"],
        network_mode=f"container:{kimoko_minio.container_id}",
        environment={
            "MINIO_ENDPOINT": "http://localhost:9000",
            "KIMOKO_STORAGE_BUCKET_WORKING": "t-sweep-working",
            "KIMOKO_STORAGE_BUCKET_ARCHIVE": ARCHIVE,
            "KIMOKO_STORAGE_BUCKET_DERIVATIVES": "t-sweep-derivatives",
            "KIMOKO_STORAGE_BUCKET_PUBLIC": "t-sweep-public",
        },
        volumes={str(source): {"bind": target, "mode": "ro"} for source, target in mounts.items()},
        remove=True,
    )
    return Accounts(kimoko_minio, keys)


@pytest.fixture
async def sessions(
    kimoko_postgres_at_head: KimokoPostgres,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    pg = kimoko_postgres_at_head
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=3,
    )
    try:
        yield session_factory(engine)
    finally:
        await engine.dispose()


@pytest.fixture
async def organization(kimoko_postgres_at_head: KimokoPostgres) -> UUID:
    organization_id = new_id()
    slug = f"org-sweep-{organization_id.hex[-12:]}"
    await _add_organization(kimoko_postgres_at_head, organization_id, slug, "{}")
    return organization_id


def _key(organization_id: UUID) -> str:
    return content_key(
        organization_id,
        new_id(),
        new_id(),
        role=FileRole.MANIFEST,
        sha256=secrets.token_hex(32),
        extension="json",
    )


def _write(accounts: Accounts, key: str) -> str:
    """Written by the account of the API, locked by the default retention of the bucket."""
    return str(
        accounts.client("private").put_object(Bucket=ARCHIVE, Key=key, Body=b"x")["VersionId"]
    )


def _versions(accounts: Accounts, key: str) -> list[str]:
    found = accounts.client("root").list_object_versions(Bucket=ARCHIVE, Prefix=key)
    return [v["VersionId"] for v in found.get("Versions", [])]


async def _reference(
    sessions: async_sessionmaker[AsyncSession], accounts: Accounts, organization_id: UUID, key: str
) -> None:
    store = S3ObjectStore(
        endpoint=accounts.minio.endpoint,
        presign_endpoint=accounts.minio.endpoint,
        buckets={Bucket.ARCHIVE: ARCHIVE},
        access_key=accounts.keys["private"][0],
        secret_key=accounts.keys["private"][1],
    )
    async with UnitOfWork(sessions, DbScope.for_organization(organization_id)) as uow:
        await FileService(store).record(
            uow,
            organization_id,
            bucket=Bucket.ARCHIVE,
            key=key,
            role=FileRole.MANIFEST,
            media_type="application/json",
            size_bytes=1,
            sha256=key.rsplit("/", 1)[1].split(".")[0],
            encryption="page_dek",
            created_by=None,
        )


def _sweep(
    sessions: async_sessionmaker[AsyncSession], accounts: Accounts, **options: int
) -> OrphanSweep:
    access, secret = accounts.keys["sweeper"]
    sweeper = S3ArchiveSweeper(
        endpoint=accounts.minio.endpoint, bucket=ARCHIVE, access_key=access, secret_key=secret
    )
    return OrphanSweep(sessions, sweeper, **options)


async def _journal(pg: KimokoPostgres, organization_id: UUID) -> list[str]:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute(
                "SELECT set_config('app.current_org_id', $1, true)", str(organization_id)
            )
            rows = await conn.fetch(
                "SELECT details->>'object_key' FROM app.audit_log"
                " WHERE operation = 'ORPHAN_PURGED' AND actor_system = 'system:orphan_sweep'"
            )
        return [r[0] for r in rows]
    finally:
        await conn.close()


async def test_only_an_old_object_that_nothing_references_is_purged_and_journalled(
    accounts: Accounts,
    sessions: async_sessionmaker[AsyncSession],
    organization: UUID,
    kimoko_postgres_at_head: KimokoPostgres,
):
    orphan, sealed = _key(organization), _key(organization)
    stranger = _key(new_id())  # an organisation the database does not know
    odd = f"{organization}/notes/{secrets.token_hex(8)}.txt"  # not a key of the archiving
    for key in (orphan, sealed, stranger, odd):
        _write(accounts, key)
    _write(accounts, orphan)  # replaced by a retry that failed too: two versions
    _write(accounts, sealed)  # an older version stays under a referenced key
    await _reference(sessions, accounts, organization, sealed)

    with clock.use_clock(clock.FrozenClock(clock.now() + LATER)):
        deleted = await _sweep(sessions, accounts).run([organization])

    assert deleted == 2
    assert _versions(accounts, orphan) == []
    assert len(_versions(accounts, sealed)) == 2  # a referenced key is never touched
    assert len(_versions(accounts, stranger)) == 1
    assert len(_versions(accounts, odd)) == 1
    assert await _journal(kimoko_postgres_at_head, organization) == [orphan, orphan]


async def test_an_object_written_less_than_a_day_ago_is_kept(
    accounts: Accounts, sessions: async_sessionmaker[AsyncSession], organization: UUID
):
    key = _key(organization)  # maybe the transaction that records it is still running
    _write(accounts, key)
    with clock.use_clock(clock.FrozenClock(clock.now() + timedelta(hours=23))):
        assert await _sweep(sessions, accounts).run([organization]) == 0
    assert len(_versions(accounts, key)) == 1


async def test_more_orphans_than_the_limit_delete_nothing(
    accounts: Accounts,
    sessions: async_sessionmaker[AsyncSession],
    organization: UUID,
    kimoko_postgres_at_head: KimokoPostgres,
):
    """What a database restored from an older backup looks like (ADR 0037)."""
    keys = [_key(organization) for _ in range(3)]
    for key in keys:
        _write(accounts, key)
    with (
        clock.use_clock(clock.FrozenClock(clock.now() + LATER)),
        pytest.raises(TooManyOrphansError),
    ):
        await _sweep(sessions, accounts, limit=2).run([organization])
    assert [len(_versions(accounts, k)) for k in keys] == [1, 1, 1]
    assert await _journal(kimoko_postgres_at_head, organization) == []


async def test_only_the_sweeper_can_delete_and_it_can_do_nothing_else(
    accounts: Accounts, organization: UUID
):
    key = _key(organization)
    version = _write(accounts, key)
    private, sweeper = accounts.client("private"), accounts.client("sweeper")
    refused = [
        lambda: private.delete_object(Bucket=ARCHIVE, Key=key, VersionId=version),
        lambda: private.delete_object(
            Bucket=ARCHIVE, Key=key, VersionId=version, BypassGovernanceRetention=True
        ),
        # Without asking for the bypass, even the sweeper is stopped by the retention.
        lambda: sweeper.delete_object(Bucket=ARCHIVE, Key=key, VersionId=version),
        lambda: sweeper.get_object(Bucket=ARCHIVE, Key=key),
        lambda: sweeper.put_object(Bucket=ARCHIVE, Key=_key(organization), Body=b"x"),
        lambda: sweeper.list_objects_v2(Bucket="t-sweep-working"),
    ]
    for attempt in refused:
        with pytest.raises(ClientError):
            attempt()
    assert _versions(accounts, key) == [version]
