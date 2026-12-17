"""Transcription of the audio blocks of an archived page (E6.1d; H-20, INV-1, INV-6).

Same scheme as `test_recognize_ocr.py`: the page is sealed as the archiving service does, then
`PageRecognition` reads it back with the key of the page and hands it to a deterministic engine (the
real model is in `tests/unit/ingestion`, `-m slow`). Canary: the transcribed text is in `page_text`
and in the encrypted file of timings, and in no journal entry, no event, no object in clear.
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
from kimoko.modules.ingestion.domain.transcription import (
    TimedWord,
    TranscriptionError,
    TranscriptionOutcome,
)
from kimoko.modules.ingestion.services.recognition import PageRecognition
from kimoko.modules.storage.api import Bucket, FileRole, FixityService, OrganizationKeys
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_page_sealer import (  # noqa: F401 - fixtures
    Draft,
    Env,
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

CANARY = "canari-e61d-parole-transcrite"


@dataclass
class FakeTranscriber:
    """A deterministic engine: every recording says `text`."""

    text: str = f"{CANARY} marché"
    failure: TranscriptionError | None = None
    truncated: bool = False
    model: str = "small"
    calls: list[int] = field(default_factory=list)

    async def version(self) -> str:
        return "1.1.0-fake"

    async def transcribe(self, audio: bytes, *, max_seconds: int) -> TranscriptionOutcome:
        self.calls.append(len(audio))
        if self.failure is not None:
            raise self.failure
        words = tuple(
            TimedWord(f" {w}", 0.5 * i, 0.5 * i + 0.4, 0.9 if w != "flou" else 0.5)
            for i, w in enumerate(self.text.split())
        )
        return TranscriptionOutcome((words,), "fr", 3.0, self.truncated)


async def _page_with_audio(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    pg: KimokoPostgres,
    people: dict[str, UUID],
    *recordings: bytes,
) -> UUID:
    user = people["sub-ben"]
    blocks: list[dict[str, Any]] = []
    for content in recordings:
        content += b"\n" + secrets.token_hex(16).encode()  # fresh: the store outlives the tests
        file_id = await _working_file(
            env, sessions, pg, user, content,
            media_type="audio/ogg", role=FileRole.BLOCK_FILE, extension="ogg",
        )  # fmt: skip
        blocks.append({"type": "audio", "file_id": str(file_id), "language": "fr"})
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
    engine: FakeTranscriber,
) -> int:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await PageRecognition(
            store=env.store, provider=env.provider, transcriber=engine
        ).recognize(uow, ORG_B, page)


async def _texts(pg: KimokoPostgres, page: UUID) -> list[Any]:
    return await _rows(
        pg,
        "SELECT engine, engine_version, is_current, plain_text, quality_score, layout_file_id"
        " FROM app.page_text WHERE page_id = $1 ORDER BY created_at",
        page,
    )


async def test_a_recording_is_transcribed_and_its_timings_are_kept_in_an_encrypted_file(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with_audio(env, sessions, pg, people, b"OggS fake recording")
    before = await _seal_state(pg, page)

    assert await _recognize(env, sessions, page, FakeTranscriber()) == 1

    (text,) = await _texts(pg, page)
    assert (text["engine"], text["engine_version"], text["is_current"]) == (
        "faster-whisper-small",
        "1.1.0-fake/1",
        True,
    )
    assert text["plain_text"] == f"{CANARY} marché"
    assert text["quality_score"] == pytest.approx(0.9)
    assert text["layout_file_id"] is not None
    assert await _seal_state(pg, page) == before  # ⛔ E6: the seal and the archive do not move

    (layout,) = await _rows(
        pg,
        "SELECT bucket::text AS bucket, role::text AS role, encryption, scan_state::text AS scan,"
        " object_key FROM app.file_object WHERE id = $1",
        text["layout_file_id"],
    )
    assert (layout["bucket"], layout["role"], layout["encryption"], layout["scan"]) == (
        "derivatives",
        "word_positions",
        "org_dek",
        "clean",
    )
    raw = b"".join(
        [c async for c in env.store.get_stream(Bucket.DERIVATIVES, layout["object_key"])]
    )
    assert CANARY.encode() not in raw  # at rest, the timings are encrypted

    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        read = await FixityService(env.store, OrganizationKeys(env.provider)).examine(
            uow, ORG_B, text["layout_file_id"], keep_content=True
        )
    assert read.ok
    assert read.content is not None
    document = json.loads(read.content)
    assert document["unit"] == "second"
    assert [w["t"] for w in document["words"]] == [CANARY, "marché"]


async def test_a_second_run_adds_nothing_and_the_engine_is_not_asked_again(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with_audio(env, sessions, pg, people, b"OggS one")
    engine = FakeTranscriber()
    assert await _recognize(env, sessions, page, engine) == 1
    assert await _recognize(env, sessions, page, engine) == 0
    assert len(await _texts(pg, page)) == 1
    assert len(engine.calls) == 1


async def test_the_journal_and_the_events_carry_identifiers_never_the_text(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with_audio(env, sessions, pg, people, b"OggS canary")
    await _recognize(env, sessions, page, FakeTranscriber(truncated=True))

    entries = await _rows(
        pg,
        "SELECT details::text AS d FROM app.audit_log WHERE operation = 'PAGE_TEXT_RECORDED'"
        " AND details->>'page_id' = $1",
        str(page),
    )
    events = await _rows(
        pg, "SELECT payload::text AS p FROM app.outbox_event WHERE event_type = 'PageTextUpdated'"
        " AND payload::text LIKE '%' || $1 || '%'",
        str(page),
    )  # fmt: skip
    assert len(entries) == len(events) == 1
    for leaked in [entries[0]["d"], events[0]["p"]]:
        assert CANARY not in leaked
    assert "faster-whisper-small" in events[0]["p"]
    assert '"truncated": true' in entries[0]["d"] or '"truncated":true' in entries[0]["d"]


@pytest.mark.parametrize("code", ["unreadable", "timeout"])
async def test_a_recording_the_engine_cannot_hear_gives_no_text_and_does_not_stop_the_job(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    code: str,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_audio(env, sessions, pg, people, b"OggS broken")
    assert (
        await _recognize(env, sessions, page, FakeTranscriber(failure=TranscriptionError(code)))
        == 0
    )
    assert await _texts(pg, page) == []


async def test_without_an_engine_a_recording_is_left_alone(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with_audio(env, sessions, pg, people, b"OggS none")
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        assert (
            await PageRecognition(store=env.store, provider=env.provider).recognize(
                uow, ORG_B, page
            )
            == 0
        )
