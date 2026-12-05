"""`app.file_object` on the real database, role `app_rw` (E3.1; DB-06, DB-07, INV-5)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import set_scope

pytestmark = pytest.mark.docker

ORG = UUID("0193a1b2-0000-7000-8000-000000000f11")
OTHER = UUID("0193a1b2-0000-7000-8000-000000000f12")
SHA = "a" * 64
INSERT = (
    "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
    " size_bytes, sha256{extra}) VALUES (gen_random_uuid(), $1, $2, $3, 'block_file',"
    " 'image/png', 3, $4{values}) RETURNING id"
)


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    owner = await owner_connection(kimoko_postgres_at_head)
    try:
        for org, slug in ((ORG, "file-a"), (OTHER, "file-b")):
            await owner.execute(
                "INSERT INTO app.organization (id, slug, name, hosting_country)"
                " VALUES ($1, $2, $2, 'CG') ON CONFLICT DO NOTHING",
                org,
                slug,
            )
    finally:
        await owner.close()
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    try:
        yield conn
    finally:
        await conn.close()


async def _insert(
    conn: asyncpg.Connection, key: str = "a/b", bucket: str = "working", org: UUID = ORG
) -> UUID:
    async with conn.transaction():
        await set_scope(conn, org=org)
        return await conn.fetchval(INSERT.format(extra="", values=""), org, bucket, key, SHA)


async def _refused(conn: asyncpg.Connection, sql: str, *args: object, org: UUID = ORG) -> str:
    async def attempt() -> None:
        async with conn.transaction():
            await set_scope(conn, org=org)
            await conn.execute(sql, *args)

    with pytest.raises(asyncpg.PostgresError) as caught:
        await attempt()
    return str(caught.value)


async def test_a_file_record_is_created_pending_and_isolated(app_rw: asyncpg.Connection):
    file_id = await _insert(app_rw)
    async with app_rw.transaction():
        await set_scope(app_rw, org=ORG)
        row = await app_rw.fetchrow("SELECT * FROM app.file_object WHERE id = $1", file_id)
        assert (row["scan_state"], row["encryption"], row["format_details"]) == (
            "pending",
            "org_dek",
            "{}",
        )
    async with app_rw.transaction():
        await set_scope(app_rw, org=OTHER)
        assert await app_rw.fetchval("SELECT count(*) FROM app.file_object") == 0
    assert "row-level security" in await _refused(
        app_rw, INSERT.format(extra="", values=""), ORG, "working", "x/y", SHA, org=OTHER
    )


@pytest.mark.parametrize(
    ("key", "bucket"),
    [("/abs", "working"), ("a/../b", "working"), ("", "working"), ("k/archive", "archive")],
)
async def test_constraints_refuse_bad_records(app_rw: asyncpg.Connection, key: str, bucket: str):
    # The archive bucket needs `page_dek`; keys are relative and free of `..`.
    message = await _refused(app_rw, INSERT.format(extra="", values=""), ORG, bucket, key, SHA)
    assert "violates check constraint" in message


async def test_the_archive_bucket_requires_the_page_key(app_rw: asyncpg.Connection):
    async with app_rw.transaction():
        await set_scope(app_rw, org=ORG)
        await app_rw.execute(
            INSERT.format(extra=", encryption", values=", 'page_dek'"), ORG, "archive", "k/ok", SHA
        )


async def test_the_hash_must_be_lowercase_hex(app_rw: asyncpg.Connection):
    message = await _refused(
        app_rw, INSERT.format(extra="", values=""), ORG, "working", "k/h", "A" * 64
    )
    assert "ck_file_object_sha256" in message


async def test_a_key_is_unique_per_organisation_and_bucket(app_rw: asyncpg.Connection):
    await _insert(app_rw, "dup/key")
    assert "uq_file_object_key" in await _refused(
        app_rw, INSERT.format(extra="", values=""), ORG, "working", "dup/key", SHA
    )
    await _insert(app_rw, "dup/key", org=OTHER)


async def test_a_file_is_never_deleted_nor_rewritten(app_rw: asyncpg.Connection):
    file_id = await _insert(app_rw, "keep/me")
    assert "permission denied" in await _refused(
        app_rw, "DELETE FROM app.file_object WHERE id = $1", file_id
    )
    for update, value in (
        ("UPDATE app.file_object SET sha256 = $1 WHERE id = $2", "c" * 64),
        ("UPDATE app.file_object SET size_bytes = $1 WHERE id = $2", 9),
        ("UPDATE app.file_object SET object_key = $1 WHERE id = $2", "z"),
    ):
        assert "permission denied" in await _refused(app_rw, update, value, file_id)


@pytest.mark.parametrize("final", ["clean", "infected", "hash_mismatch", "rejected_type"])
async def test_a_verification_result_is_final(app_rw: asyncpg.Connection, final: str):
    file_id = await _insert(app_rw, f"scan/{final}")
    update = "UPDATE app.file_object SET scan_state = $1 WHERE id = $2"
    async with app_rw.transaction():
        await set_scope(app_rw, org=ORG)
        await app_rw.execute(update, "scanning", file_id)
        await app_rw.execute(update, final, file_id)
    for other in ("clean", "pending", "scanning", "infected"):
        if other != final:
            assert "file_scan_state_final" in await _refused(app_rw, update, other, file_id)


async def test_pending_cannot_come_back_and_details_stay_updatable(app_rw: asyncpg.Connection):
    file_id = await _insert(app_rw, "scan/back")
    async with app_rw.transaction():
        await set_scope(app_rw, org=ORG)
        await app_rw.execute(
            "UPDATE app.file_object SET scan_state = 'scanning' WHERE id = $1", file_id
        )
        await app_rw.execute(
            'UPDATE app.file_object SET format_details = \'{"pdfa": "3b"}\' WHERE id = $1',
            file_id,
        )
    assert "file_scan_state_final" in await _refused(
        app_rw, "UPDATE app.file_object SET scan_state = 'pending' WHERE id = $1", file_id
    )
