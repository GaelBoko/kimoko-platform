"""Light Opus copies of the audio blocks of an archived page (E6.3b; H-20, INV-1, INV-6).

Same scheme as `test_derivatives.py`: the page is sealed as the archiving service does, then
`PageDerivatives` reads it back with the key of the page and hands each recording to a deterministic
encoder (the real ffmpeg is the last test, `-m slow`, skipped where it is not installed). Canary:
what the recording says in its tags is in no derivative and no journal entry.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import io
import shutil
import wave
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.ingestion.domain.derivatives import (
    Derivative,
    DerivativeError,
    DerivativeKind,
)
from kimoko.modules.ingestion.providers.opus_derivatives import OpusDerivatives
from kimoko.modules.ingestion.providers.webp_derivatives import WebpDerivatives
from kimoko.modules.ingestion.services.derivatives import PageDerivatives
from kimoko.modules.storage.api import Bucket, FixityService, OrganizationKeys
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_derivatives import _jpeg
from tests.integration.archiving.test_page_sealer import (  # noqa: F401 - fixtures
    Env,
    _rows,
    client,
    env,
    store,
)
from tests.integration.archiving.test_recognize_audio import _page_with_audio
from tests.integration.archiving.test_recognize_ocr import _page_with
from tests.integration.archiving.test_recognize_pdf import _seal_state
from tests.integration.documents.conftest import people  # noqa: F401 - fixture
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker

CANARY = "canari-e63b-etiquette-privee"


@dataclass
class FakeOpus:
    """A deterministic encoder: the light copy is a tenth of the recording, or what `fail` says."""

    failure: DerivativeError | None = None
    size: int | None = None
    calls: list[int] = field(default_factory=list)
    versions: int = 0

    async def version(self) -> str:
        self.versions += 1
        return "5.1.6-fake/1"

    async def from_audio(self, audio: bytes) -> Derivative:
        self.calls.append(len(audio))
        if self.failure is not None:
            raise self.failure
        data = b"OggS" + bytes(audio[4:])[: (self.size or len(audio) // 10)]
        return Derivative(
            DerivativeKind.LIGHT_COPY, data, None, None, media_type="audio/ogg", extension="opus"
        )


def _recording(size: int = 4000) -> bytes:
    return b"OggS" + (CANARY.encode() + b" ") * 3 + bytes(range(256)) * (size // 256)


@pytest.fixture
def images() -> Any:
    pool = WebpDerivatives(workers=1, timeout_seconds=120)
    yield pool
    pool.close()


async def _make(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    page: UUID,
    maker: WebpDerivatives,
    audio: Any,
) -> int:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await PageDerivatives(
            maker, store=env.store, provider=env.provider, audio=audio
        ).make(uow, ORG_B, page)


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


async def test_a_recording_gets_an_encrypted_opus_light_copy_and_the_seal_does_not_move(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    images: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_audio(env, sessions, pg, people, _recording())
    before = await _seal_state(pg, page)
    encoder = FakeOpus()

    assert await _make(env, sessions, page, images, encoder) == 1

    (row,) = await _derivatives(pg, page)
    assert (row["block_type"], row["kind"], row["engine"]) == (
        "audio",
        "light_copy",
        "ffmpeg-libopus",
    )
    assert row["engine_version"] == "5.1.6-fake/1"
    assert (row["bucket"], row["role"], row["encryption"], row["scan"]) == (
        "derivatives",
        "light_copy",
        "org_dek",
        "clean",
    )
    assert (row["media_type"], row["object_key"].endswith(".opus")) == ("audio/ogg", True)
    assert await _seal_state(pg, page) == before  # ⛔ E6: the seal and the archive do not move

    raw = b"".join([c async for c in env.store.get_stream(Bucket.DERIVATIVES, row["object_key"])])
    assert raw[:4] != b"OggS"  # at rest, the derivative is encrypted
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        fixity = FixityService(env.store, OrganizationKeys(env.provider))
        read = await fixity.examine(uow, ORG_B, row["file_id"], keep_content=True)
    assert read.ok
    assert read.content is not None
    assert read.content.startswith(b"OggS")


async def test_a_second_run_adds_nothing(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    images: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_audio(env, sessions, pg, people, _recording())
    encoder = FakeOpus()
    assert await _make(env, sessions, page, images, encoder) == 1
    assert await _make(env, sessions, page, images, encoder) == 0
    assert len(encoder.calls) == 1  # the run is found again, the recording is not encoded twice
    assert len(await _derivatives(pg, page)) == 1


async def test_a_light_copy_that_is_not_lighter_is_not_kept(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    images: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_audio(env, sessions, pg, people, _recording())
    assert await _make(env, sessions, page, images, FakeOpus(size=10_000)) == 0
    assert await _derivatives(pg, page) == []


async def test_an_unreadable_recording_does_not_stop_the_other_blocks(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    images: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with(
        env, sessions, pg, people, ("image", _jpeg(600, 400))
    )  # an image page: no recording
    encoder = FakeOpus(failure=DerivativeError("unreadable"))
    assert await _make(env, sessions, page, images, encoder) == 1  # the thumbnail
    assert encoder.versions == 0  # ffmpeg is not asked about when there is no recording

    audio_page = await _page_with_audio(env, sessions, pg, people, _recording(512))
    assert await _make(env, sessions, audio_page, images, encoder) == 0
    assert await _derivatives(pg, audio_page) == []


async def test_without_an_encoder_the_recordings_are_left_alone(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    images: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_audio(env, sessions, pg, people, _recording())
    assert await _make(env, sessions, page, images, None) == 0
    assert await _derivatives(pg, page) == []


async def test_the_journal_carries_identifiers_never_the_content(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    images: WebpDerivatives,
):
    pg = kimoko_postgres_at_head
    page = await _page_with_audio(env, sessions, pg, people, _recording())
    await _make(env, sessions, page, images, FakeOpus())
    (entry,) = await _rows(
        pg,
        "SELECT details::text AS d, actor_system AS a FROM app.audit_log"
        " WHERE operation = 'PAGE_DERIVATIVE_RECORDED' AND details->>'page_id' = $1",
        str(page),
    )
    assert CANARY not in entry["d"]
    assert entry["a"] == "system:derivatives"
    assert "ffmpeg-libopus" in entry["d"]


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
async def test_the_real_encoder_makes_an_ogg_opus_smaller_than_the_original():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(44100)
        wav.writeframes(bytes(range(256)) * 700 * 4)
    original = buffer.getvalue()

    encoder = OpusDerivatives()
    assert (await encoder.version()).endswith("/1")
    light = await encoder.from_audio(original)

    assert light.data[:4] == b"OggS"
    assert b"OpusHead" in light.data[:64]
    assert len(light.data) < len(original)
