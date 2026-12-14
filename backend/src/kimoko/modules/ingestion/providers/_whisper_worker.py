"""What runs in the transcription process (E6.1d, ADR 0042).

Speech recognition parses untrusted audio with native libraries and holds a model in memory: it
runs in a process of its own, which the parent kills if it overruns. It receives 16 kHz mono 16-bit
samples (already decoded by `ffmpeg`) and returns timed words; nothing is read from the host but the
model directory, nothing is written, and nothing is downloaded (`local_files_only`).
"""

from __future__ import annotations

from typing import Any

__all__ = ["transcribe"]

_model: Any = None
_model_key: tuple[str, str | None] | None = None


def _load(model: str, model_dir: str | None) -> Any:  # noqa: ANN401 - untyped library
    """The model, loaded once per process (a second run of the same process reuses it)."""
    global _model, _model_key
    if _model is None or _model_key != (model, model_dir):
        from faster_whisper import WhisperModel

        _model = WhisperModel(
            model,
            device="cpu",
            compute_type="int8",
            cpu_threads=1,
            download_root=model_dir,
            local_files_only=True,
        )
        _model_key = (model, model_dir)
    return _model


def transcribe(
    pcm: bytes, model: str, model_dir: str | None
) -> tuple[list[list[tuple[str, float, float, float | None]]], str | None, float]:
    """`(segments of (text, start, end, probability), language, duration)` of the samples."""
    import numpy as np

    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    segments, info = _load(model, model_dir).transcribe(
        samples, word_timestamps=True, vad_filter=True, beam_size=1
    )
    out: list[list[tuple[str, float, float, float | None]]] = []
    for segment in segments:  # a generator: the work happens here
        words: list[tuple[str, float, float, float | None]] = [
            (w.word, float(w.start), float(w.end), float(w.probability))
            for w in (segment.words or [])
        ]
        if words:
            out.append(words)
    language = getattr(info, "language", None)
    return out, language if isinstance(language, str) else None, len(samples) / 16_000
