"""Optical recognition of the images and scanned PDFs of a page (E6.1c; H-20, ADR 0041).

Pure: what an engine read goes in (pages of positioned words), what is recorded comes out: the
plain text, its quality, and the positions of the words (the file `word_positions`, linked by
`page_text.layout_file_id`, used to highlight a hit on the page).

`quality_score` is the mean confidence of the engine over the words it kept, from 0 to 1. A text is
cut at `MAX_TEXT_CHARS` (`page_text.search_vector` is limited to 1 MiB by PostgreSQL) and the cut is
journalled; the positions never go beyond the text kept.

`parse_hocr` reads the hOCR of Tesseract with the standard HTML parser: nothing is executed, no
entity or external resource is resolved.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Final, Protocol

__all__ = [
    "ENGINE",
    "MAX_PAGES",
    "MAX_PIXELS",
    "MAX_TEXT_CHARS",
    "OcrEngine",
    "OcrError",
    "OcrOutcome",
    "OcrPage",
    "OcrWord",
    "RecognizedText",
    "engine_version",
    "parse_hocr",
    "recognized",
]

ENGINE: Final = "tesseract:fra"
REVISION: Final = "1"  # of our assembly of the pages; the version of the engine comes with it
MAX_TEXT_CHARS: Final = 500_000
MAX_PAGES: Final = 50  # of a scanned PDF; the following pages are not read (journalled `truncated`)
MAX_PIXELS: Final = 50_000_000  # of an image or of a rendered page; above it nothing is read
POSITIONS_VERSION: Final = 1
PAGE_SEPARATOR: Final = "\n\n"

_BBOX: Final = re.compile(r"\bbbox\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)")
_CONFIDENCE: Final = re.compile(r"\bx_wconf\s+(-?\d+(?:\.\d+)?)")


class OcrError(Exception):
    """An image or PDF that cannot be read: `too_large`, `unreadable`, `timeout`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class OcrWord:
    text: str
    left: int
    top: int
    right: int
    bottom: int
    confidence: float | None  # 0 to 100, as the engine gives it; `None` if it gave none


@dataclass(frozen=True, slots=True)
class OcrPage:
    width: int
    height: int
    # paragraphs of lines of words
    paragraphs: tuple[tuple[tuple[OcrWord, ...], ...], ...] = field(default=())


@dataclass(frozen=True, slots=True)
class OcrOutcome:
    pages: tuple[OcrPage, ...]
    page_count: int  # pages of the document; more than `len(pages)` if the rest was not read


class OcrEngine(Protocol):
    async def version(self) -> str:
        """The version of the engine, as it identifies a run. Raises `RuntimeError` if the engine
        or its French data is not installed (a defect of the image, not of the document)."""
        ...

    async def recognize_image(self, image: bytes, *, max_pixels: int) -> OcrOutcome:
        """Raises `OcrError`."""
        ...

    async def recognize_pdf(self, pdf: bytes, *, max_pages: int, max_pixels: int) -> OcrOutcome:
        """The pages of a PDF are rendered, then read. Raises `OcrError`."""
        ...


@dataclass(frozen=True, slots=True)
class RecognizedText:
    text: str
    quality: float | None
    positions: bytes
    truncated: bool


def engine_version(tool_version: str) -> str:
    """The version of a run: a new engine or a new assembly is a new run (`uq_page_text_run`)."""
    return f"{tool_version}/{REVISION}"


class _HocrParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pages: list[OcrPage] = []
        self._size = (0, 0)
        self._paragraphs: list[list[list[OcrWord]]] = []
        self._word_box: tuple[int, int, int, int] | None = None
        self._word_confidence: float | None = None
        self._word_text: list[str] = []
        self._depth = 0  # of the tags opened inside a word

    def finish(self) -> None:
        if self._size != (0, 0) or self._paragraphs:
            self._close_page()

    def _close_page(self) -> None:
        paragraphs = tuple(
            tuple(tuple(line) for line in paragraph if line)
            for paragraph in self._paragraphs
            if any(paragraph)
        )
        self.pages.append(OcrPage(self._size[0], self._size[1], paragraphs))
        self._paragraphs = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._word_box is not None:
            self._depth += 1
            return
        values = dict(attrs)
        classes = (values.get("class") or "").split()
        title = values.get("title") or ""
        if "ocr_page" in classes:
            if self._size != (0, 0) or self._paragraphs:
                self._close_page()
            box = _BBOX.search(title)
            self._size = (int(box[3]), int(box[4])) if box else (0, 0)
            self._paragraphs = []
        elif "ocr_par" in classes:
            self._paragraphs.append([])
        elif "ocr_line" in classes:
            if not self._paragraphs:
                self._paragraphs.append([])
            self._paragraphs[-1].append([])
        elif "ocrx_word" in classes:
            box = _BBOX.search(title)
            if box is None:
                return
            self._word_box = (int(box[1]), int(box[2]), int(box[3]), int(box[4]))
            found = _CONFIDENCE.search(title)
            self._word_confidence = float(found[1]) if found else None
            self._word_text = []
            self._depth = 0

    def handle_endtag(self, tag: str) -> None:
        if self._word_box is None:
            return
        if self._depth > 0:
            self._depth -= 1
            return
        text = "".join(self._word_text).strip()
        left, top, right, bottom = self._word_box
        self._word_box = None
        if not text:
            return
        if not self._paragraphs:
            self._paragraphs.append([])
        if not self._paragraphs[-1]:
            self._paragraphs[-1].append([])
        confidence = self._word_confidence
        if confidence is not None and confidence < 0:
            confidence = None  # Tesseract's "unknown"; `x_wconf 0` is a real, bad reading
        word = OcrWord(text, left, top, right, bottom, confidence)
        self._paragraphs[-1][-1].append(word)

    def handle_data(self, data: str) -> None:
        if self._word_box is not None:
            self._word_text.append(data)


def parse_hocr(hocr: str) -> tuple[OcrPage, ...]:
    """The pages of an hOCR document: paragraphs, lines and words with their boxes."""
    parser = _HocrParser()
    parser.feed(hocr)
    parser.close()
    parser.finish()
    return tuple(parser.pages)


def recognized(
    pages: Sequence[OcrPage], tool_version: str, *, limit: int = MAX_TEXT_CHARS
) -> RecognizedText | None:
    """The text, quality and positions of the pages read; `None` if no word was read."""
    parts: list[str] = []
    length = 0
    truncated = False
    confidences: list[float] = []
    out_pages: list[dict[str, object]] = []
    for number, page in enumerate(pages, start=1):
        words_out: list[dict[str, object]] = []
        for paragraph in page.paragraphs:
            for line in paragraph:
                for word in line:
                    separator = _separator(parts, word, paragraph, line)
                    if length + len(separator) + len(word.text) > limit:
                        truncated = True
                        break
                    parts.append(separator)
                    parts.append(word.text)
                    start = length + len(separator)
                    length = start + len(word.text)
                    entry: dict[str, object] = {
                        "t": word.text,
                        "b": [word.left, word.top, word.right, word.bottom],
                        "o": start,
                    }
                    if word.confidence is not None:
                        entry["c"] = word.confidence
                        confidences.append(word.confidence)
                    words_out.append(entry)
                if truncated:
                    break
            if truncated:
                break
        out_pages.append(
            {"page": number, "width": page.width, "height": page.height, "words": words_out}
        )
        if truncated:
            break
    text = "".join(parts)
    if not text:
        return None
    quality = (
        None
        if not confidences
        else round(min(1.0, max(0.0, sum(confidences) / len(confidences) / 100)), 4)
    )
    document = {
        "version": POSITIONS_VERSION,
        "engine": ENGINE,
        "engine_version": engine_version(tool_version),
        "unit": "pixel",
        "pages": out_pages,
    }
    positions = json.dumps(document, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return RecognizedText(text, quality, positions.encode("utf-8"), truncated)


def _separator(
    parts: list[str],
    word: OcrWord,
    paragraph: tuple[tuple[OcrWord, ...], ...],
    line: tuple[OcrWord, ...],
) -> str:
    """What goes before a word: nothing at the start, a space inside a line, a break between
    lines, a blank line between paragraphs and between pages."""
    if not parts:
        return ""
    if word is line[0]:
        if line is paragraph[0]:
            return PAGE_SEPARATOR
        return "\n"
    return " "
