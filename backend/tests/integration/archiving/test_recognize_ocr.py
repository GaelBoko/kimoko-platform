"""OCR of the image and scanned PDF blocks of an archived page (E6.1c; H-20, INV-1, INV-6).

The page is sealed as the archiving service does, then `PageRecognition` reads it back with the key
of the page and hands it to a deterministic engine (the real Tesseract is in `tests/slow`). Canary:
the recognised text is in `page_text` and in the encrypted file of positions, and in no journal
entry, no event, no object in clear. The page, its seal and the archive are the same before and
after (⛔ E6).
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.ingestion.domain.ocr import (
    OcrError,
    OcrOutcome,
    OcrPage,
    OcrWord,
)
from kimoko.modules.ingestion.providers.pypdf_extractor import PypdfExtractor
from kimoko.modules.ingestion.services.recognition import PageRecognition
from kimoko.modules.storage.api import Bucket, FileRole, FixityService, OrganizationKeys
from tests.fixtures.pdfs import blank_pdf, text_pdf
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_page_sealer import (  # noqa: F401 - fixtures
    Draft,
    Env,
    _one,
    _rows,
    _seal,
    _working_file,
    client,
    env,
    store,
)
from tests.integration.archiving.test_recognize_pdf import _seal_state
from tests.integration.documents.conftest import people  # noqa: F401 - fixture
from tests.integration.documents.test_pages_api import _add, _document
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker

CANARY = "canari-e61c-texte-reconnu"


def _scanned(text: str) -> OcrOutcome:
    words = tuple(
        OcrWord(w, 10 * i, 10, 10 * i + 9, 30, 90.0 if w != "flou" else 40.0)
        for i, w in enumerate(text.split())
    )
    return OcrOutcome((OcrPage(1000, 800, ((words,),)),), 1)


@dataclass
class FakeOcr:
    """A deterministic engine: every image and every page reads `text`."""

    text: str = f"{CANARY} marché"
    failure: OcrError | None = None
    pages: int = 1
    images: list[int] = field(default_factory=list)
    pdfs: list[int] = field(default_factory=list)

    async def version(self) -> str:
        return "5.3.0-fake"

    async def recognize_image(self, image: bytes, *, max_pixels: int) -> OcrOutcome:
        self.images.append(len(image))
        if self.failure is not None:
            raise self.failure
        return _scanned(self.text)

    async def recognize_pdf(self, pdf: bytes, *, max_pages: int, max_pixels: int) -> OcrOutcome:
        self.pdfs.append(len(pdf))
        if self.failure is not None:
            raise self.failure
        one = _scanned(self.text)
        return OcrOutcome(one.pages * min(self.pages, max_pages), self.pages)


async def _page_with(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    pg: KimokoPostgres,
    people: dict[str, UUID],
    *files: tuple[str, bytes],
) -> UUID:
    """A page of Ben, sealed, with one block per `(type, content)`."""
    user = people["sub-ben"]
    blocks: list[dict[str, Any]] = []
    for kind, content in files:
        content += b"\n%" + secrets.token_hex(16).encode()  # fresh: the store outlives the tests
        media = "application/pdf" if kind == "pdf" else "image/png"
        file_id = await _working_file(
            env, sessions, pg, user, content,
            media_type=media, role=FileRole.BLOCK_FILE, extension=kind[:3],
        )  # fmt: skip
        blocks.append({"type": kind, "file_id": str(file_id), "language": "fr"})
    document_id = await _document(env.client)
    created = await _add(env.client, document_id, title="Titre", author_label="Ben", blocks=blocks)
    assert created.status_code == 201, created.text
    preview = await _working_file(
        env, sessions, pg, user, b"%PDF-1.7 apercu " + secrets.token_bytes(500),
        media_type="application/pdf", role=FileRole.ARCHIVAL_RENDITION, extension="pdf",
    )  # fmt: skip
    page = UUID(created.json()["id"])
    await _seal(env, sessions, user, Draft(page, UUID(document_id), preview, b"", b""))
    return page


async def _recognize(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    page: UUID,
    engine: FakeOcr,
    *,
    extractor: PypdfExtractor | None = None,
) -> int:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await PageRecognition(
            store=env.store, provider=env.provider, extractor=extractor, ocr_engine=engine
        ).recognize(uow, ORG_B, page)


async def _texts(pg: KimokoPostgres, page: UUID) -> list[Any]:
    return await _rows(
        pg,
        "SELECT t.engine, t.engine_version, t.is_current, t.plain_text, t.quality_score,"
        " t.layout_file_id, b.type::text AS block_type FROM app.page_text t"
        " JOIN app.block b ON b.id = t.block_id WHERE t.page_id = $1 ORDER BY b.position",
        page,
    )


async def test_an_image_is_read_and_its_positions_are_kept_in_an_encrypted_file(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", b"\x89PNG fake image"))
    before = await _seal_state(pg, page)
    engine = FakeOcr()

    assert await _recognize(env, sessions, page, engine) == 1

    (text,) = await _texts(pg, page)
    assert (text["block_type"], text["engine"], text["is_current"]) == (
        "image",
        "tesseract:fra",
        True,
    )
    assert text["engine_version"] == "5.3.0-fake/1"
    assert text["plain_text"] == f"{CANARY} marché"
    assert text["quality_score"] == pytest.approx(0.9)  # a `real` column
    assert text["layout_file_id"] is not None
    assert await _seal_state(pg, page) == before  # ⛔ E6: the seal and the archive do not move

    (layout,) = await _rows(
        pg,
        "SELECT bucket::text AS bucket, role::text AS role, encryption, scan_state::text AS scan,"
        " media_type, object_key FROM app.file_object WHERE id = $1",
        text["layout_file_id"],
    )
    assert (layout["bucket"], layout["role"], layout["encryption"], layout["scan"]) == (
        "derivatives",
        "word_positions",
        "org_dek",
        "clean",
    )
    assert layout["media_type"] == "application/json"
    raw = b"".join(
        [c async for c in env.store.get_stream(Bucket.DERIVATIVES, layout["object_key"])]
    )
    assert CANARY.encode() not in raw  # at rest, the positions are encrypted

    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        read = await FixityService(env.store, OrganizationKeys(env.provider)).examine(
            uow, ORG_B, text["layout_file_id"], keep_content=True
        )
    assert read.ok  # the organisation key opens it, and the hash recorded is the clear one
    assert read.content is not None
    document = json.loads(read.content)
    assert [w["t"] for w in document["pages"][0]["words"]] == [CANARY, "marché"]


async def test_a_scanned_pdf_is_read_but_a_pdf_with_a_text_layer_is_not(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with(
        env, sessions, pg, people, ("pdf", blank_pdf(2)), ("pdf", text_pdf("Le texte natif"))
    )
    engine = FakeOcr(pages=2)
    pool = PypdfExtractor(workers=1, timeout_seconds=60)
    try:
        assert await _recognize(env, sessions, page, engine, extractor=pool) == 2
    finally:
        pool.close()

    scan, native = await _texts(pg, page)
    assert (scan["engine"], scan["layout_file_id"] is not None) == ("tesseract:fra", True)
    assert (native["engine"], native["layout_file_id"]) == ("pdf-text-layer", None)
    assert len(engine.pdfs) == 1  # the PDF with a text layer never went to the OCR
    assert scan["plain_text"].count(CANARY) == 2  # two pages


async def test_a_second_run_adds_nothing_and_the_engine_is_not_asked_again(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", b"\x89PNG one"))
    engine = FakeOcr()
    assert await _recognize(env, sessions, page, engine) == 1
    assert await _recognize(env, sessions, page, engine) == 0
    assert len(await _texts(pg, page)) == 1
    assert len(engine.images) == 1


async def test_the_journal_and_the_events_carry_identifiers_never_the_text(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", b"\x89PNG canary"))
    await _recognize(env, sessions, page, FakeOcr())

    entries = await _rows(
        pg, "SELECT details::text AS d FROM app.audit_log WHERE operation = 'PAGE_TEXT_RECORDED'"
    )
    events = await _rows(
        pg, "SELECT payload::text AS p FROM app.outbox_event WHERE event_type = 'PageTextUpdated'"
    )
    assert len(entries) == len(events) == 1
    for leaked in [entries[0]["d"], events[0]["p"]]:
        assert CANARY not in leaked
    assert "tesseract:fra" in events[0]["p"]


@pytest.mark.parametrize("code", ["too_large", "unreadable", "timeout"])
async def test_an_image_the_engine_cannot_read_gives_no_text_and_does_not_stop_the_job(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    code: str,
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", b"\x89PNG broken"))
    assert await _recognize(env, sessions, page, FakeOcr(failure=OcrError(code))) == 0
    assert await _texts(pg, page) == []


async def test_a_text_cut_by_the_page_limit_is_journalled(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("pdf", blank_pdf(1)))
    engine = FakeOcr(pages=80)  # the PDF has more pages than the OCR reads
    assert await _recognize(env, sessions, page, engine) == 1
    (entry,) = await _rows(
        pg,
        "SELECT details->>'truncated' AS t FROM app.audit_log"
        " WHERE operation = 'PAGE_TEXT_RECORDED'",
    )
    assert entry["t"] == "true"


async def test_an_archive_object_that_changed_is_not_read_and_is_reported(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", b"\x89PNG tampered"))
    (row,) = await _rows(
        pg,
        "SELECT object_key FROM app.file_object WHERE bucket = 'archive'"
        " AND role::text = 'block_file' AND object_key LIKE '%' || $1 || '%'",
        str(page),
    )
    await env.store.put_stream(
        Bucket.ARCHIVE, row["object_key"], _one(secrets.token_bytes(300)), overwrite=True
    )
    engine = FakeOcr()

    assert await _recognize(env, sessions, page, engine) == 0
    assert engine.images == []  # never handed to the engine
    assert await _texts(pg, page) == []
    failed = await _rows(pg, "SELECT 1 FROM app.outbox_event WHERE event_type = 'FixityFailed'")
    assert len(failed) == 1
