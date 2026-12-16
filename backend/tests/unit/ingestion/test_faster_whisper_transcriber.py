"""The process boundary of the transcription (E6.1d; ADR 0042).

`ffmpeg` and the model are in the image of `worker-ingest`; without them the real reading is
skipped (`@pytest.mark.slow`, tiny model in CI).
"""

from __future__ import annotations

import math
import shutil
import struct
import wave
from io import BytesIO

import pytest

from kimoko.modules.ingestion.domain.transcription import TranscriptionError
from kimoko.modules.ingestion.providers.faster_whisper_transcriber import FasterWhisperTranscriber


def _wav(seconds: float, rate: int = 8000) -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        frames = int(seconds * rate)
        out.writeframes(
            b"".join(
                struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate)))
                for i in range(frames)
            )
        )
    return buffer.getvalue()


async def test_an_engine_that_is_not_installed_is_a_defect_of_the_image():
    transcriber = FasterWhisperTranscriber(ffmpeg="kimoko-no-such-ffmpeg")
    try:
        with pytest.raises(RuntimeError):
            await transcriber.version()
    finally:
        transcriber.close()


async def test_the_model_is_part_of_the_engine():
    assert FasterWhisperTranscriber(model="tiny").model == "tiny"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
class TestWithFfmpeg:
    def test_what_is_not_audio_is_unreadable(self):
        transcriber = FasterWhisperTranscriber()
        with pytest.raises(TranscriptionError) as error:
            transcriber._decode(b"not an audio file", 60)
        assert error.value.code == "unreadable"

    def test_audio_is_decoded_to_16_khz_mono_and_cut_at_the_limit(self):
        transcriber = FasterWhisperTranscriber()
        pcm = transcriber._decode(_wav(3.0), 2)
        assert len(pcm) == 2 * 16_000 * 2
        short = transcriber._decode(_wav(1.0), 60)
        assert abs(len(short) - 16_000 * 2) < 2_000
