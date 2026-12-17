"""Assembly of the text and the timings of a recording (E6.1d; ADR 0042). Pure."""

from __future__ import annotations

import json

from kimoko.modules.ingestion.domain import transcription
from kimoko.modules.ingestion.domain.transcription import (
    TimedWord,
    TranscriptionOutcome,
    recognized,
)


def _outcome(*segments: list[TimedWord], truncated: bool = False) -> TranscriptionOutcome:
    return TranscriptionOutcome(tuple(tuple(s) for s in segments), "fr", 12.5, truncated)


def _read(outcome: TranscriptionOutcome, **kwargs: int) -> transcription.RecognizedSpeech | None:
    return recognized(outcome, model="small", tool_version="1.2.0", **kwargs)


def test_words_are_joined_by_a_space_and_segments_by_a_line_break():
    speech = _read(
        _outcome(
            [TimedWord(" Bonjour", 0.0, 0.5, 0.9), TimedWord("à", 0.5, 0.6, 0.8)],
            [TimedWord("tous", 1.0, 1.4, 1.0)],
        )
    )
    assert speech is not None
    assert speech.text == "Bonjour à\ntous"
    assert speech.truncated is False


def test_quality_is_the_mean_probability_and_none_without_any():
    speech = _read(_outcome([TimedWord("a", 0, 1, 0.5), TimedWord("b", 1, 2, 1.0)]))
    assert speech is not None
    assert speech.quality == 0.75
    none = _read(_outcome([TimedWord("a", 0, 1, None)]))
    assert none is not None
    assert none.quality is None


def test_the_timings_point_into_the_text():
    speech = _read(_outcome([TimedWord("un", 0.0, 0.25, 0.9)], [TimedWord("deux", 1.0, 1.5, 0.7)]))
    assert speech is not None
    document = json.loads(speech.positions)
    assert (document["unit"], document["language"], document["duration"]) == ("second", "fr", 12.5)
    assert document["engine"] == "faster-whisper-small"
    assert document["engine_version"] == "1.2.0/1"
    for word in document["words"]:
        offset = word["o"]
        assert speech.text[offset : offset + len(word["t"])] == word["t"]
    assert [(w["i"], w["s"], w["e"]) for w in document["words"]] == [
        (0, 0.0, 0.25),
        (1, 1.0, 1.5),
    ]


def test_no_word_gives_no_text():
    assert _read(_outcome()) is None
    assert _read(_outcome([TimedWord("  ", 0, 1, 0.9)])) is None


def test_a_text_over_the_limit_is_cut_with_its_timings():
    speech = _read(
        _outcome(
            [TimedWord("abc", 0, 1, 1.0), TimedWord("def", 1, 2, 1.0)], [TimedWord("g", 2, 3, 1)]
        ),
        limit=5,
    )
    assert speech is not None
    assert (speech.text, speech.truncated) == ("abc", True)
    assert [w["t"] for w in json.loads(speech.positions)["words"]] == ["abc"]


def test_a_recording_cut_by_the_duration_limit_is_reported_truncated():
    speech = _read(_outcome([TimedWord("a", 0, 1, 1.0)], truncated=True))
    assert speech is not None
    assert speech.truncated is True


def test_an_end_before_the_start_is_not_written():
    speech = _read(_outcome([TimedWord("a", 2.0, 1.0, 1.0)]))
    assert speech is not None
    word = json.loads(speech.positions)["words"][0]
    assert word["e"] >= word["s"]


def test_a_model_and_a_version_make_a_run_of_their_own():
    assert transcription.engine_name("medium") == "faster-whisper-medium"
    assert transcription.engine_version("1.2.0") == "1.2.0/1"
