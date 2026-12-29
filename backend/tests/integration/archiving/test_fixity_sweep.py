"""`ArchiveFixitySweep` and the alert `admin.on_fixity_failed` on the real database and a real
MinIO (E13.2a, ADR 0092; INV-1, INV-6). The replica is simulated by a second bucket of the same
MinIO, filled by copying the archive bucket as replication would.

Canary: the text and the title of the pages reach neither the checks, the journal, the outbox nor
the notifications.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import contextlib
import secrets
from typing import Any, cast
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.config import WorkerSettings
from kimoko.core.handlers import run_handler
from kimoko.core.jobs import JobResources
from kimoko.modules.admin import handlers
from kimoko.modules.archiving.api import ArchiveFixitySweep, SealVerification
from kimoko.modules.storage.api import Bucket, FixityFailed, S3ObjectStore
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_page_sealer import (  # noqa: F401 - fixtures
    CANARY,
    Env,
    _one,
    client,
    env,
    store,
)
from tests.integration.archiving.test_seal_verify_api import _rows, _sealed_page
from tests.integration.documents.conftest import people  # noqa: F401 - fixture
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker

REPLICA_BUCKET = "t-archive-replica"


@pytest.fixture
def replica(kimoko_minio: KimokoMinio) -> S3ObjectStore:
    """A second bucket holding a copy of every object of the archive, under the same keys."""
    client = kimoko_minio.client()
    with contextlib.suppress(client.exceptions.BucketAlreadyOwnedByYou):
        client.create_bucket(Bucket=REPLICA_BUCKET)
    return S3ObjectStore(
        endpoint=kimoko_minio.endpoint,
        presign_endpoint=kimoko_minio.endpoint,
        buckets={Bucket.ARCHIVE: REPLICA_BUCKET},
        access_key=kimoko_minio.access_key,
        secret_key=kimoko_minio.secret_key,
    )


def _replicate(kimoko_minio: KimokoMinio) -> None:
    client = kimoko_minio.client()
    source = kimoko_minio.buckets["archive"]
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=source):
        for item in page.get("Contents", []):
            client.copy_object(
                Bucket=REPLICA_BUCKET,
                Key=item["Key"],
                CopySource={"Bucket": source, "Key": item["Key"]},
            )


def _sweep(
    sessions: async_sessionmaker[AsyncSession], env: Env, store: S3ObjectStore, copy: str
) -> ArchiveFixitySweep:
    return ArchiveFixitySweep(sessions, SealVerification(store, env.provider, copy_location=copy))


async def _checks(pg: KimokoPostgres, page: UUID, copy: str) -> list[str]:
    rows = await _rows(
        pg,
        "SELECT c.outcome FROM app.fixity_check c JOIN app.file_object f"
        " ON f.id = c.file_object_id WHERE c.copy_location = $2"
        " AND f.object_key LIKE '%' || $1 || '%' ORDER BY c.outcome",
        str(page),
        copy,
    )
    return [r["outcome"] for r in rows]


async def _alter(pg: KimokoPostgres, store: S3ObjectStore, page: UUID) -> None:
    (row,) = await _rows(
        pg,
        "SELECT object_key FROM app.file_object WHERE bucket = 'archive'"
        " AND role::text = 'archival_rendition' AND object_key LIKE '%' || $1 || '%'",
        str(page),
    )
    await store.put_stream(
        Bucket.ARCHIVE, row["object_key"], _one(secrets.token_bytes(200)), overwrite=True
    )


async def test_the_daily_share_takes_the_pages_checked_least_recently(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    first = await _sealed_page(env, sessions, pg, people)
    second = await _sealed_page(env, sessions, pg, people)
    sweep = _sweep(sessions, env, env.store, "primary")

    assert sorted(await sweep.due(ORG_B, every=True)) == sorted([first, second])
    today = await sweep.due(ORG_B)
    assert len(today) == 1  # ceil(2 / 30)
    report = await sweep.run(ORG_B)
    assert (report.pages, report.failed, report.errors) == (1, 0, 0)
    assert report.ok

    (tomorrow,) = await sweep.due(ORG_B)
    assert tomorrow != today[0]  # never checked comes before checked
    assert set(await _checks(pg, today[0], "primary")) == {"ok"}
    assert await _checks(pg, tomorrow, "primary") == []


async def test_an_altered_replica_is_found_and_raises_the_alert(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    kimoko_minio: KimokoMinio,
    replica: S3ObjectStore,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _sealed_page(env, sessions, pg, people)
    _replicate(kimoko_minio)
    await _alter(pg, replica, page)

    report = await _sweep(sessions, env, replica, "replica").run(ORG_B, page_ids=[page])
    primary = await _sweep(sessions, env, env.store, "primary").run(ORG_B, page_ids=[page])

    assert (report.copy_location, report.pages, report.failed) == ("replica", 1, 1)
    assert primary.ok  # the primary was not touched
    outcomes = await _checks(pg, page, "replica")
    assert len([o for o in outcomes if o != "ok"]) == 1
    assert {o for o in outcomes if o != "ok"} <= {"mismatch", "unreadable"}
    journal = await _rows(
        pg,
        "SELECT operation::text AS op, details FROM app.audit_log"
        " WHERE operation::text = 'FIXITY_FAILED'",
    )
    assert [r["op"] for r in journal] == ["FIXITY_FAILED"]
    assert '"replica"' in str(journal[0]["details"])
    events = await _rows(
        pg,
        "SELECT id, payload::text AS payload FROM app.outbox_event"
        " WHERE event_type = 'FixityFailed'",
    )
    assert len(events) == 1
    assert "replica" in events[0]["payload"]

    applied = await run_handler(
        sessions,
        handler="admin.on_fixity_failed",
        event=FixityFailed,
        body=handlers.on_fixity_failed,
        event_id=str(events[0]["id"]),
        event_type=FixityFailed.event_type,
        organization_id=str(ORG_B),
        resources=JobResources(sessions, settings=cast(WorkerSettings, object())),
    )
    assert applied
    notified = await _rows(
        pg,
        "SELECT user_id, object_type, params::text AS params FROM app.notification"
        " WHERE kind = 'fixity_failed'",
    )
    assert {r["user_id"] for r in notified} == {people["sub-dan"], people["sub-cleo"]}
    assert {r["object_type"] for r in notified} == {"file_object"}
    assert {r["params"] for r in notified} == {'{"copy_location": "replica"}'}

    written: list[Any] = [*journal, *events, *notified]
    assert CANARY not in str(written)


async def test_the_database_is_compared_with_the_manifest_on_the_primary_only(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    kimoko_minio: KimokoMinio,
    replica: S3ObjectStore,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _sealed_page(env, sessions, pg, people)
    _replicate(kimoko_minio)
    await _owner_sql(pg, ORG_B, "ALTER TABLE app.block DISABLE TRIGGER USER")
    try:
        await _owner_sql(
            pg,
            ORG_B,
            "UPDATE app.block SET text_plain = 'Un autre texte' WHERE page_id = $1"
            " AND type = 'text'",
            page,
        )
    finally:
        await _owner_sql(pg, ORG_B, "ALTER TABLE app.block ENABLE TRIGGER USER")

    on_replica = await _sweep(sessions, env, replica, "replica").run(ORG_B, page_ids=[page])
    on_primary = await _sweep(sessions, env, env.store, "primary").run(ORG_B, page_ids=[page])

    assert on_replica.ok  # the objects of the replica are intact
    assert on_primary.failed == 1  # the manifest no longer says what the database holds


async def test_a_page_that_is_not_archived_is_skipped(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    report = await _sweep(sessions, env, env.store, "primary").run(ORG_B, page_ids=[UUID(int=7)])

    assert (report.pages, report.skipped, report.errors) == (0, 1, 0)
    assert await _rows(kimoko_postgres_at_head, "SELECT id FROM app.fixity_check") == []
