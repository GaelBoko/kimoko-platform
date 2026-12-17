"""Thumbnails and light copies of the image and PDF blocks of an archived page (E6.3a).

INV-1, INV-6.

The page is sealed as the archiving service does, then `PageDerivatives` reads it back with the key
of the page and reduces it with the real Pillow and pypdfium2 (no external tool is needed). Canary:
what the original carried in its metadata is in no derivative, the derivatives are encrypted at
rest and in no journal entry. The page, its seal and the archive are the same before and after
(⛔ E6).
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import secrets
from io import BytesIO
from typing import Any
from uuid import UUID

import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.ingestion.providers.webp_derivatives import WebpDerivatives
from kimoko.modules.ingestion.repositories import block_derivative
from kimoko.modules.ingestion.services.derivatives import PageDerivatives
from kimoko.modules.storage.api import Bucket, FixityService, OrganizationKeys
from tests.fixtures.pdfs import text_pdf
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_page_sealer import (  # noqa: F401 - fixtures
    Env,
    _one,
    _rows,
    client,
    env,
    store,
)
from tests.integration.archiving.test_recognize_ocr import _page_with
from tests.integration.archiving.test_recognize_pdf import _seal_state
from tests.integration.documents.conftest import people  # noqa: F401 - fixture
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker

CANARY = "canari-e63a-metadonnee-privee"


def _jpeg(width: int, height: int) -> bytes:
    exif = Image.Exif()
    exif[0x010E] = CANARY
    buffer = BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, format="JPEG", exif=exif.tobytes())
    return buffer.getvalue()


@pytest.fixture
def maker() -> Any:
    pool = WebpDerivatives(workers=1, timeout_seconds=120)
    yield pool
    pool.close()


async def _make(
    env: Env, sessions: async_sessionmaker[AsyncSession], page: UUID, maker: WebpDerivatives
) -> int:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await PageDerivatives(maker, store=env.store, provider=env.provider).make(
            uow, ORG_B, page
        )


async def _derivatives(pg: KimokoPostgres, page: UUID) -> list[Any]:
    return await _rows(
        pg,
        "SELECT d.kind, d.engine, d.engine_version, d.source_sha256, d.file_id, b.type::text"
        " AS block_type, f.bucket::text AS bucket, f.role::text AS role, f.encryption,"
        " f.scan_state::text AS scan, f.media_type, f.object_key"
        " FROM app.block_derivative d JOIN app.block b ON b.id = d.block_id"
        " JOIN app.file_object f ON f.id = d.file_id WHERE d.page_id = $1"
        " ORDER BY b.position, d.kind",
        page,
    )


async def test_a_large_photo_gets_a_thumbnail_and_a_light_copy_without_its_metadata(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    maker: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", _jpeg(2400, 1200)))
    before = await _seal_state(pg, page)

    assert await _make(env, sessions, page, maker) == 2

    light, thumbnail = await _derivatives(pg, page)
    assert (thumbnail["kind"], light["kind"]) == ("thumbnail", "light_copy")
    for row, role in ((thumbnail, "thumbnail"), (light, "light_copy")):
        assert (row["bucket"], row["role"], row["encryption"], row["scan"]) == (
            "derivatives",
            role,
            "org_dek",
            "clean",
        )
        assert row["media_type"] == "image/webp"
        assert row["engine"] == "pillow"
        assert len(row["source_sha256"]) == 64
    assert await _seal_state(pg, page) == before  # ⛔ E6: the seal and the archive do not move

    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        fixity = FixityService(env.store, OrganizationKeys(env.provider))
        sizes = {}
        for row in (thumbnail, light):
            raw = b"".join(
                [c async for c in env.store.get_stream(Bucket.DERIVATIVES, row["object_key"])]
            )
            assert b"WEBP" not in raw[:64]  # at rest, the derivative is encrypted
            read = await fixity.examine(uow, ORG_B, row["file_id"], keep_content=True)
            assert read.ok  # the organisation key opens it, the hash recorded is the clear one
            assert read.content is not None
            assert CANARY.encode() not in read.content  # nothing of the EXIF goes through
            with Image.open(BytesIO(read.content)) as image:
                assert image.format == "WEBP"
                sizes[row["kind"]] = image.size
    assert sizes == {"thumbnail": (320, 160), "light_copy": (1600, 800)}


async def test_a_small_image_has_a_thumbnail_only_and_a_pdf_the_thumbnail_of_its_first_page(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    maker: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with(
        env, sessions, pg, people, ("image", _jpeg(600, 400)), ("pdf", text_pdf("Un", "Deux"))
    )
    assert await _make(env, sessions, page, maker) == 2
    image, pdf = await _derivatives(pg, page)
    assert (image["block_type"], image["kind"], image["engine"]) == ("image", "thumbnail", "pillow")
    assert (pdf["block_type"], pdf["kind"], pdf["engine"]) == ("pdf", "thumbnail", "pypdfium2")


async def test_a_second_run_adds_nothing(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    maker: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", _jpeg(2000, 1000)))
    assert await _make(env, sessions, page, maker) == 2
    assert await _make(env, sessions, page, maker) == 0
    assert len(await _derivatives(pg, page)) == 2


async def test_the_latest_derivative_of_each_kind_is_read_back(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    maker: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", _jpeg(2000, 1000)))
    await _make(env, sessions, page, maker)
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        latest = await block_derivative.latest_of_page(uow.session, ORG_B, page)
    assert sorted(item.kind for item in latest) == ["light_copy", "thumbnail"]


async def test_a_text_block_has_no_derivative_and_an_unreadable_image_does_not_stop_the_job(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    maker: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with(
        env, sessions, pg, people, ("image", b"not an image"), ("image", _jpeg(500, 500))
    )
    assert await _make(env, sessions, page, maker) == 1  # the readable one only
    (only,) = await _derivatives(pg, page)
    assert only["kind"] == "thumbnail"


async def test_the_journal_carries_identifiers_never_the_content(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    maker: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", _jpeg(2000, 1000)))
    await _make(env, sessions, page, maker)
    entries = await _rows(
        pg,
        "SELECT details::text AS d, actor_system AS a FROM app.audit_log"
        " WHERE operation = 'PAGE_DERIVATIVE_RECORDED' AND details->>'page_id' = $1",
        str(page),
    )
    assert len(entries) == 2
    for entry in entries:
        assert CANARY not in entry["d"]
        assert entry["a"] == "system:derivatives"
        assert "pillow" in entry["d"]


async def test_an_altered_archive_object_is_never_reduced_and_is_reported(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    maker: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", _jpeg(2000, 1000)))
    (row,) = await _rows(
        pg,
        "SELECT object_key FROM app.file_object WHERE bucket = 'archive'"
        " AND role::text = 'block_file' AND object_key LIKE '%' || $1 || '%'",
        str(page),
    )
    await env.store.put_stream(
        Bucket.ARCHIVE, row["object_key"], _one(secrets.token_bytes(300)), overwrite=True
    )

    assert await _make(env, sessions, page, maker) == 0
    assert await _derivatives(pg, page) == []
    failed = await _rows(pg, "SELECT 1 FROM app.outbox_event WHERE event_type = 'FixityFailed'")
    assert len(failed) == 1
