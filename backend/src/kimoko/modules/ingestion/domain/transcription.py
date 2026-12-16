"""Transcription of the audio blocks of a page (E6.1d; H-20, ADR 0042).

Pure: what an engine heard goes in (segments of timed words), what is recorded comes out: the plain
text, its quality, and the timings of the words (the file `word_positions`, linked by
`page_text.layout_file_id`, used to follow a hit in the recording).

`quality_score` is the mean probability of the engine over the words it kept, from 0 to 1. A text
is cut at `MAX_TEXT_CHARS` (`page_text.search_vector` is limited to 1 MiB by PostgreSQL) and the
cut is journalled; the timings never go beyond the text kept. A recording longer than
`MAX_DURATION_SECONDS` is transcribed up to that point only (`TranscriptionOutcome.truncated`).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Protocol

__all__ = [
    "ENGINE_PREFIX",
    "MAX_DURATION_SECONDS",
    "MAX_TEXT_CHARS",
    "RECOGNIZED_SAMPLE_RATE",
    "RecognizedSpeech",
    "TimedWord",
    "TranscriptionEngine",
    "TranscriptionError",
    "TranscriptionOutcome",
    "engine_name",
    "engine_version",
    "recognized",
]

ENGINE_PREFIX: Final = "faster-whisper"
REVISION: Final = "1"  # of our assembly of the segments; the version of the engine comes with it
MAX_TEXT_CHARS: Final = 500_000
MAX_DURATION_SECONDS: Final = 3600  # of a recording; the rest is not heard (journalled `truncated`)
RECOGNIZED_SAMPLE_RATE: Final = 16_000  # Hz, mono: what the engine is fed
POSITIONS_VERSION: Final = 1
SEGMENT_SEPARATOR: Final = "\n"


class TranscriptionError(Exception):
    """A recording that cannot be heard: `unreadable`, `timeout`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class TimedWord:
    text: str
    start: float  # seconds from the beginning of the recording
    end: float
    probability: float | None  # 0 to 1, as the engine gives it; `None` if it gave none


@dataclass(frozen=True, slots=True)
class TranscriptionOutcome:
    segments: tuple[tuple[TimedWord, ...], ...]
    language: str | None  # detected, BCP 47 primary subtag
    duration_seconds: float  # of what was heard
    truncated: bool = False  # the recording is longer than `MAX_DURATION_SECONDS`


class TranscriptionEngine(Protocol):
    @property
    def model(self) -> str:
        """The model of the engine (`small`), part of the name of a run."""
        ...

    async def version(self) -> str:
        """The version of the engine, as it identifies a run. Raises `RuntimeError` if the engine,
        its model or `ffmpeg` is not installed (a defect of the image, not of the recording)."""
        ...

    async def transcribe(self, audio: bytes, *, max_seconds: int) -> TranscriptionOutcome:
        """Raises `TranscriptionError`."""
        ...


@dataclass(frozen=True, slots=True)
class RecognizedSpeech:
    text: str
    quality: float | None
    positions: bytes
    truncated: bool


def engine_name(model: str) -> str:
    """`faster-whisper-small`: a model is an engine of its own (DATABASE_DESIGN, `page_text`)."""
    return f"{ENGINE_PREFIX}-{model}"


def engine_version(tool_version: str) -> str:
    """The version of a run: a new engine or a new assembly is a new run (`uq_page_text_run`)."""
    return f"{tool_version}/{REVISION}"


def recognized(
    outcome: TranscriptionOutcome,
    *,
    model: str,
    tool_version: str,
    limit: int = MAX_TEXT_CHARS,
) -> RecognizedSpeech | None:
    """The text, quality and timings of a recording; `None` if no word was heard."""
    parts: list[str] = []
    length = 0
    truncated = outcome.truncated
    cut = False
    probabilities: list[float] = []
    words_out: list[dict[str, object]] = []
    for segment in outcome.segments:
        for word in segment:
            text = word.text.strip()
            if not text:
                continue
            separator = _separator(parts, word is segment[0])
            if length + len(separator) + len(text) > limit:
                truncated = cut = True
                break
            parts.append(separator)
            parts.append(text)
            start = length + len(separator)
            length = start + len(text)
            entry: dict[str, object] = {
                "i": len(words_out),
                "t": text,
                "s": round(word.start, 3),
                "e": round(max(word.end, word.start), 3),
                "o": start,
            }
            if word.probability is not None:
                entry["p"] = round(word.probability, 4)
                probabilities.append(word.probability)
            words_out.append(entry)
        if cut:
            break
    text = "".join(parts)
    if not text:
        return None
    quality = (
        None
        if not probabilities
        else round(min(1.0, max(0.0, sum(probabilities) / len(probabilities))), 4)
    )
    document: dict[str, object] = {
        "version": POSITIONS_VERSION,
        "engine": engine_name(model),
        "engine_version": engine_version(tool_version),
        "unit": "second",
        "language": outcome.language,
        "duration": round(outcome.duration_seconds, 3),
        "words": words_out,
    }
    positions = json.dumps(document, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return RecognizedSpeech(text, quality, positions.encode("utf-8"), truncated)


def _separator(parts: Sequence[str], first_of_segment: bool) -> str:
    """Nothing at the start, a line break between segments, a space inside one."""
    if not parts:
        return ""
    return SEGMENT_SEPARATOR if first_of_segment else " "
