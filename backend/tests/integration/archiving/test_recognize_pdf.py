"""The text layer of a PDF block of an archived page (E6.1b; H-20, INV-1, INV-6, ADR 0040).

A page is sealed as the archiving service does (the PDF is rewritten under the key of the page in
`archive`), then `PageRecognition` reads it back with that key. Canary: the text of the PDF is in
`page_text` and in no journal entry, no event. The page, its seal and the archive are the same
before and after (⛔ E6).
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.ingestion.providers.pypdf_extractor import PypdfExtractor
from kimoko.modules.ingestion.services.recognition import (
    PageRecognition,
    RecognitionUnavailableError,
)
from kimoko.modules.storage.api import Bucket, FileRole, LocalKeyProvider
from tests.fixtures.pdfs import blank_pdf, encrypted_pdf, text_pdf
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
from tests.integration.documents.conftest import people  # noqa: F401 - fixture
from tests.integration.documents.test_blocks_api import _text
from tests.integration.documents.test_pages_api import _add, _document
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker

CANARY = "canari-e61b-texte-du-pdf"
NATIVE = "canari-e61b-texte-natif"


@pytest.fixture
async def extractor() -> AsyncIterator[PypdfExtractor]:
    pool = PypdfExtractor(workers=1, timeout_seconds=60)
    yield pool
    pool.close()


async def _page_with_pdf(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    pg: KimokoPostgres,
    people: dict[str, UUID],
    pdf: bytes,
    *,
    twice: bool = False,
) -> UUID:
    """A page of Ben, sealed: a text block and a PDF block (twice if asked)."""
    user = people["sub-ben"]
    pdf += b"\n%" + secrets.token_hex(16).encode()  # fresh per test: the store outlives the tests
    block_file = await _working_file(
        env, sessions, pg, user, pdf,
        media_type="application/pdf", role=FileRole.BLOCK_FILE, extension="pdf",
    )  # fmt: skip
    blocks: list[dict[str, Any]] = [
        _text(NATIVE),
        {"type": "pdf", "file_id": str(block_file), "caption": "Scan", "language": "fr"},
    ]
    if twice:
        blocks.append({"type": "pdf", "file_id": str(block_file)})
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
    extractor: PypdfExtractor,
    *,
    provider: LocalKeyProvider | None = None,
) -> int:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await PageRecognition(
            store=env.store, provider=provider or env.provider, extractor=extractor
        ).recognize(uow, ORG_B, page)


async def _texts(pg: KimokoPostgres, page: UUID) -> list[Any]:
    return await _rows(
        pg,
        "SELECT t.engine, t.engine_version, t.is_current, t.plain_text, t.quality_score,"
        " b.type::text AS block_type FROM app.page_text t JOIN app.block b ON b.id = t.block_id"
        " WHERE t.page_id = $1 ORDER BY b.position, t.created_at",
        page,
    )


async def _seal_state(pg: KimokoPostgres, page: UUID) -> tuple[Any, ...]:
    queries = (
        ("SELECT state::text, number, sealed_hash, archival_file_id FROM app.page"
         " WHERE id = $1", (page,)),
        ("SELECT id, position, type::text, text_plain, file_id FROM app.block"
         " WHERE page_id = $1 ORDER BY position", (page,)),
        ("SELECT manifest_file_id, manifest_sha256 FROM app.page_seal WHERE page_id = $1", (page,)),
        ("SELECT id, object_key, sha256 FROM app.file_object WHERE bucket = 'archive'"
         " ORDER BY id", ()),
    )  # fmt: skip
    state = []
    for sql, args in queries:
        state.append(tuple(tuple(row) for row in await _rows(pg, sql, *args)))
    return tuple(state)


async def test_the_text_layer_of_a_pdf_is_read_back_from_the_archive_and_recorded(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    extractor: PypdfExtractor,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_pdf(env, sessions, pg, people, text_pdf(CANARY, "Le marché"))
    before = await _seal_state(pg, page)

    assert await _recognize(env, sessions, page, extractor) == 2  # the text block and the PDF

    native, pdf = await _texts(pg, page)
    assert (native["engine"], native["plain_text"]) == ("native-text", NATIVE)
    assert (pdf["block_type"], pdf["engine"], pdf["is_current"]) == ("pdf", "pdf-text-layer", True)
    assert pdf["engine_version"].startswith("pypdf-")
    assert CANARY in pdf["plain_text"]
    assert "marché" in pdf["plain_text"]
    assert pdf["quality_score"] is None  # a text layer does not say how good it is
    assert await _seal_state(pg, page) == before  # ⛔ E6: the seal and the archive do not move


async def test_a_second_run_adds_nothing_and_a_pdf_used_twice_is_read_once_per_block(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    extractor: PypdfExtractor,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_pdf(env, sessions, pg, people, text_pdf(CANARY), twice=True)
    assert await _recognize(env, sessions, page, extractor) == 3
    assert await _recognize(env, sessions, page, extractor) == 0
    assert len(await _texts(pg, page)) == 3


async def test_the_journal_and_the_events_carry_identifiers_never_the_text(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    extractor: PypdfExtractor,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_pdf(env, sessions, pg, people, text_pdf(CANARY))
    await _recognize(env, sessions, page, extractor)

    entries = await _rows(
        pg, "SELECT details::text AS d FROM app.audit_log WHERE operation = 'PAGE_TEXT_RECORDED'"
    )
    events = await _rows(
        pg, "SELECT payload::text AS p FROM app.outbox_event WHERE event_type = 'PageTextUpdated'"
    )
    assert len(entries) == len(events) == 2
    for leaked in [e["d"] for e in entries] + [e["p"] for e in events]:
        assert CANARY not in leaked
        assert NATIVE not in leaked
    assert any("pdf-text-layer" in e["p"] for e in events)


@pytest.mark.parametrize(
    ("label", "pdf"),
    [
        ("scan", blank_pdf(2)),
        ("password", encrypted_pdf("Secret", "mot-de-passe-fictif")),
        ("damaged", b"%PDF-1.7 not really a pdf " * 20),
    ],
)
async def test_a_pdf_without_readable_text_gives_none_and_the_other_blocks_go_on(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    extractor: PypdfExtractor,
    label: str,
    pdf: bytes,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_pdf(env, sessions, pg, people, pdf)
    assert await _recognize(env, sessions, page, extractor) == 1, label
    (only,) = await _texts(pg, page)
    assert only["engine"] == "native-text"


async def test_an_archive_object_that_changed_is_not_indexed_and_is_reported(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    extractor: PypdfExtractor,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_pdf(env, sessions, pg, people, text_pdf(CANARY))
    (row,) = await _rows(
        pg,
        "SELECT object_key FROM app.file_object WHERE bucket = 'archive'"
        " AND role::text = 'block_file' AND object_key LIKE '%' || $1 || '%'",
        str(page),
    )
    await env.store.put_stream(
        Bucket.ARCHIVE, row["object_key"], _one(secrets.token_bytes(300)), overwrite=True
    )

    assert await _recognize(env, sessions, page, extractor) == 1  # only the text block
    assert [t["engine"] for t in await _texts(pg, page)] == ["native-text"]
    failed = await _rows(pg, "SELECT 1 FROM app.outbox_event WHERE event_type = 'FixityFailed'")
    assert len(failed) == 1
    journal = await _rows(pg, "SELECT 1 FROM app.audit_log WHERE operation = 'FIXITY_FAILED'")
    assert len(journal) == 1


async def test_a_key_service_that_fails_stops_the_job_and_a_retry_succeeds(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    extractor: PypdfExtractor,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_pdf(env, sessions, pg, people, text_pdf(CANARY))
    with pytest.raises(RecognitionUnavailableError):
        await _recognize(
            env, sessions, page, extractor, provider=LocalKeyProvider(secrets.token_bytes(48))
        )
    assert await _texts(pg, page) == []  # nothing half recorded
    assert await _recognize(env, sessions, page, extractor) == 2
