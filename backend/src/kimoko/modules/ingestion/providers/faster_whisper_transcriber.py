"""`TranscriptionEngine` with faster-whisper (E6.1d, ADR 0042).

Two kinds of process, both bounded in time and killed if they overrun:
- `ffmpeg`, one process per recording: any audio container in, 16 kHz mono 16-bit samples out, cut
  at the limit of duration;
- a `spawn`ed process (`_whisper_worker`) that holds the model and hears the samples, the same
  scheme as the OCR (ADR 0041).

The container of `worker-ingest` has no outbound network (CLAUDE.md §10.3): the model is embedded
in the image and loaded from a directory, never downloaded.
"""

from __future__ import annotations

import asyncio
import multiprocessing
import os
import subprocess
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor
from importlib import metadata
from typing import Final

from kimoko.modules.ingestion.domain.transcription import (
    RECOGNIZED_SAMPLE_RATE,
    TimedWord,
    TranscriptionError,
    TranscriptionOutcome,
)
from kimoko.modules.ingestion.providers import _whisper_worker

__all__ = ["FasterWhisperTranscriber"]

DEFAULT_MODEL: Final = "small"
DEFAULT_DECODE_TIMEOUT_SECONDS: Final = 300.0
DEFAULT_TRANSCRIBE_TIMEOUT_SECONDS: Final = 3600.0  # CPU, int8: about real time for `small`
_BYTES_PER_SECOND: Final = RECOGNIZED_SAMPLE_RATE * 2


class FasterWhisperTranscriber:
    def __init__(
        self,
        *,
        model: str = DEFAULT_MODEL,
        model_dir: str | None = None,
        ffmpeg: str = "ffmpeg",
        decode_timeout_seconds: float = DEFAULT_DECODE_TIMEOUT_SECONDS,
        transcribe_timeout_seconds: float = DEFAULT_TRANSCRIBE_TIMEOUT_SECONDS,
    ) -> None:
        self._model = model
        self._model_dir = model_dir
        self._ffmpeg = ffmpeg
        self._decode_timeout = decode_timeout_seconds
        self._transcribe_timeout = transcribe_timeout_seconds
        self._pool: ProcessPoolExecutor | None = None
        self._version: str | None = None

    @property
    def model(self) -> str:
        return self._model

    async def version(self) -> str:
        if self._version is None:
            try:
                library = metadata.version("faster-whisper")
            except metadata.PackageNotFoundError:
                raise RuntimeError("faster-whisper is not installed") from None
            try:
                await asyncio.to_thread(self._run_ffmpeg, ["-version"], None, 30.0)
            except TranscriptionError:
                raise RuntimeError("ffmpeg is not usable: it does not answer") from None
            self._version = library
        return self._version

    async def transcribe(self, audio: bytes, *, max_seconds: int) -> TranscriptionOutcome:
        pcm = await asyncio.to_thread(self._decode, audio, max_seconds)
        if not pcm:
            raise TranscriptionError("unreadable")
        truncated = len(pcm) >= max_seconds * _BYTES_PER_SECOND  # the limit cut the recording
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(
            self._executor(), _whisper_worker.transcribe, pcm, self._model, self._model_dir
        )
        try:
            segments, language, duration = await asyncio.wait_for(future, self._transcribe_timeout)
        except TimeoutError:
            self._discard_pool()
            raise TranscriptionError("timeout") from None
        except BrokenExecutor:
            self._discard_pool()
            raise TranscriptionError("unreadable") from None
        return TranscriptionOutcome(
            tuple(tuple(TimedWord(*word) for word in segment) for segment in segments),
            language,
            duration,
            truncated,
        )

    def close(self) -> None:
        self._discard_pool()

    # --- Processes -------------------------------------------------------------------------

    def _executor(self) -> ProcessPoolExecutor:
        if self._pool is None:
            # `spawn`: a forked process would inherit the worker's connections and keys. One
            # process: the model is large and the CPU is bounded.
            self._pool = ProcessPoolExecutor(
                max_workers=1, mp_context=multiprocessing.get_context("spawn")
            )
        return self._pool

    def _discard_pool(self) -> None:
        pool, self._pool = self._pool, None
        if pool is None:
            return
        for process in list(getattr(pool, "_processes", {}).values()):
            process.terminate()  # an overrunning transcription must not keep a CPU
        pool.shutdown(wait=False, cancel_futures=True)

    def _decode(self, audio: bytes, max_seconds: int) -> bytes:
        arguments = [
            "-nostdin", "-v", "error", "-i", "pipe:0", "-vn", "-map", "0:a:0",
            "-t", str(max_seconds), "-ac", "1", "-ar", str(RECOGNIZED_SAMPLE_RATE),
            "-f", "s16le", "pipe:1",
        ]  # fmt: skip
        return self._run_ffmpeg(arguments, audio, self._decode_timeout)

    def _run_ffmpeg(self, arguments: list[str], stdin: bytes | None, limit: float) -> bytes:
        # A thread and `subprocess.run` (not an asyncio subprocess): it works on every event loop,
        # and the child is killed when the delay runs out.
        env = {key: os.environ[key] for key in ("PATH",) if key in os.environ}
        try:
            done = subprocess.run(  # noqa: S603 - fixed binary, arguments we build, no shell
                [self._ffmpeg, *arguments],
                input=stdin,
                capture_output=True,
                env=env,
                timeout=limit,
                check=False,
            )
        except FileNotFoundError:
            raise RuntimeError("ffmpeg is not installed") from None
        except subprocess.TimeoutExpired:
            raise TranscriptionError("timeout") from None
        if done.returncode != 0:
            raise TranscriptionError("unreadable")
        return done.stdout
