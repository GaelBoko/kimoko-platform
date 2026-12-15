"""`AudioReducer` with ffmpeg and libopus (E6.3b, ADR 0044).

One `ffmpeg` process per recording, bounded in time and killed if it overruns: any audio container
in (stdin), Opus at 48 kbps in an Ogg container out (stdout), no temporary file. Nothing of the
original is copied: no tag, no cover picture, no chapter. The container of `worker-ingest` has no
outbound network (CLAUDE.md §10.3); nothing here needs one.
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
from typing import Final

from kimoko.modules.ingestion.domain.derivatives import (
    AUDIO_BITRATE,
    MEDIA_TYPE_AUDIO,
    Derivative,
    DerivativeError,
    DerivativeKind,
    engine_version,
)

__all__ = ["OpusDerivatives"]

DEFAULT_TIMEOUT_SECONDS: Final = 600.0
_VERSION = re.compile(rb"ffmpeg version (\S+)")
_OPUS_ENCODER = re.compile(rb"^\s*A\S*\s+libopus\b", re.MULTILINE)


class OpusDerivatives:
    def __init__(
        self, *, ffmpeg: str = "ffmpeg", timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    ) -> None:
        self._ffmpeg = ffmpeg
        self._timeout = timeout_seconds
        self._version: str | None = None

    async def version(self) -> str:
        if self._version is None:
            try:
                banner = await asyncio.to_thread(
                    self._run, ["-hide_banner", "-version"], None, 30.0
                )
                encoders = await asyncio.to_thread(
                    self._run, ["-hide_banner", "-encoders"], None, 30.0
                )
            except DerivativeError:
                raise RuntimeError("ffmpeg is not usable: it does not answer") from None
            found = _VERSION.search(banner)
            if found is None:
                raise RuntimeError("ffmpeg is not usable: it does not answer")
            if _OPUS_ENCODER.search(encoders) is None:
                raise RuntimeError("ffmpeg has no Opus encoder (libopus)")
            self._version = engine_version(found.group(1).decode("ascii", "replace"))
        return self._version

    async def from_audio(self, audio: bytes) -> Derivative:
        light = await asyncio.to_thread(self._encode, audio)
        if not light:
            raise DerivativeError("unreadable")
        return Derivative(
            DerivativeKind.LIGHT_COPY,
            light,
            None,
            None,
            media_type=MEDIA_TYPE_AUDIO,
            extension="opus",
        )

    def _encode(self, audio: bytes) -> bytes:
        arguments = [
            "-nostdin", "-v", "error", "-i", "pipe:0",
            "-vn", "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
            "-af", "aformat=channel_layouts=mono|stereo",  # as the original, two channels at most
            "-ar", "48000", "-c:a", "libopus", "-b:a", str(AUDIO_BITRATE),
            "-fflags", "+bitexact", "-f", "ogg", "pipe:1",
        ]  # fmt: skip
        return self._run(arguments, audio, self._timeout)

    def _run(self, arguments: list[str], stdin: bytes | None, limit: float) -> bytes:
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
            raise DerivativeError("timeout") from None
        if done.returncode != 0:
            raise DerivativeError("unreadable")
        return done.stdout
