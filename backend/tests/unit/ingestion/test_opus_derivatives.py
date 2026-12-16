"""Light audio copies: the rule of what is kept and the command of ffmpeg (E6.3b; ADR 0044).

`subprocess.run` is replaced: what is checked is the command and what crosses the process boundary.
The real encoder is in `tests/integration/archiving/test_derivatives_audio.py` (`-m slow`).
"""

from __future__ import annotations

import subprocess
from typing import Any

import pytest

from kimoko.modules.ingestion.domain.derivatives import (
    DerivativeError,
    DerivativeKind,
    keeps_light_audio,
)
from kimoko.modules.ingestion.providers import opus_derivatives
from kimoko.modules.ingestion.providers.opus_derivatives import OpusDerivatives

BANNER = b"ffmpeg version 5.1.6-0+deb12u1 Copyright (c) 2000-2024 the FFmpeg developers\n"
ENCODERS = b" A....D libopus              libopus Opus (codec opus)\n A....D aac   AAC\n"


class FakeRun:
    def __init__(
        self,
        *,
        output: bytes = b"OggS-light",
        code: int = 0,
        encoders: bytes = ENCODERS,
        missing: bool = False,
        slow: bool = False,
    ) -> None:
        self.calls: list[tuple[list[str], bytes | None, dict[str, Any]]] = []
        self._output, self._code, self._banner = output, code, BANNER
        self._encoders, self._missing, self._slow = encoders, missing, slow

    def __call__(self, command: list[str], **options: Any) -> subprocess.CompletedProcess[bytes]:
        self.calls.append((command, options.get("input"), options))
        if self._missing:
            raise FileNotFoundError
        if self._slow:
            raise subprocess.TimeoutExpired(command, options["timeout"])
        if "-version" in command:
            return subprocess.CompletedProcess(command, 0, self._banner, b"")
        if "-encoders" in command:
            return subprocess.CompletedProcess(command, 0, self._encoders, b"")
        return subprocess.CompletedProcess(command, self._code, self._output, b"")


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch) -> FakeRun:
    fake = FakeRun()
    monkeypatch.setattr(opus_derivatives.subprocess, "run", fake)
    return fake


@pytest.mark.parametrize(
    ("original", "light", "kept"),
    [(1000, 400, True), (1000, 1000, False), (1000, 1200, False), (1000, 0, False)],
)
def test_a_light_copy_is_kept_only_if_it_is_lighter(original: int, light: int, kept: bool):
    assert keeps_light_audio(original, light) is kept


async def test_the_recording_goes_in_by_stdin_and_the_light_copy_comes_out_by_stdout(run: FakeRun):
    made = await OpusDerivatives().from_audio(b"original recording")

    (command, stdin, options) = run.calls[0]
    assert stdin == b"original recording"
    assert command[command.index("-b:a") + 1] == "48000"
    assert command[command.index("-c:a") + 1] == "libopus"
    assert command[-3:] == ["-f", "ogg", "pipe:1"]
    assert command[command.index("-map_metadata") + 1] == "-1"  # no tag of the original
    assert "-map_chapters" in command
    assert "-vn" in command  # no cover picture
    assert options["env"].keys() <= {"PATH"}  # nothing of the worker's environment
    assert (made.kind, made.data) == (DerivativeKind.LIGHT_COPY, b"OggS-light")
    assert (made.media_type, made.extension) == ("audio/ogg", "opus")
    assert (made.width, made.height) == (None, None)


async def test_the_channels_of_the_original_are_kept_up_to_two(run: FakeRun):
    await OpusDerivatives().from_audio(b"x")
    command = run.calls[0][0]
    assert command[command.index("-af") + 1] == "aformat=channel_layouts=mono|stereo"


@pytest.mark.parametrize("fake", [FakeRun(code=1), FakeRun(output=b"")])
async def test_a_recording_that_ffmpeg_cannot_read_is_unreadable(
    fake: FakeRun, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(opus_derivatives.subprocess, "run", fake)
    with pytest.raises(DerivativeError) as error:
        await OpusDerivatives().from_audio(b"x")
    assert error.value.code == "unreadable"


async def test_an_encoding_that_overruns_is_a_timeout(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(opus_derivatives.subprocess, "run", FakeRun(slow=True))
    with pytest.raises(DerivativeError) as error:
        await OpusDerivatives(timeout_seconds=1).from_audio(b"x")
    assert error.value.code == "timeout"


async def test_the_version_of_a_run_names_ffmpeg_and_our_parameters(run: FakeRun):
    assert await OpusDerivatives().version() == "5.1.6-0+deb12u1/1"
    assert await OpusDerivatives().version() == "5.1.6-0+deb12u1/1"


async def test_ffmpeg_without_libopus_or_absent_is_a_defect_of_the_image(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(opus_derivatives.subprocess, "run", FakeRun(encoders=b" A....D aac AAC\n"))
    with pytest.raises(RuntimeError, match="libopus"):
        await OpusDerivatives().version()
    monkeypatch.setattr(opus_derivatives.subprocess, "run", FakeRun(missing=True))
    with pytest.raises(RuntimeError, match="not installed"):
        await OpusDerivatives().version()
