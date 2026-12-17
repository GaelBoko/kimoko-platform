"""The text layer of a PDF block (E6.1b; H-20, ADR 0040).

Pure: what the extractor reads goes in, the text to record comes out. A text layer says nothing of
its own quality (it may come from an older, poor OCR): `quality_score` stays unknown (`NULL`).
`page_text.search_vector` is a generated `tsvector`, which PostgreSQL limits to 1 MiB: a text is cut
at `MAX_TEXT_CHARS` and the cut is journalled (`truncated`); splitting a long PDF over several rows
would break "one current text per block" (DB-14) and is left to a later migration.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Protocol

__all__ = [
    "ENGINE",
    "MAX_TEXT_CHARS",
    "ExtractedPdf",
    "PdfText",
    "PdfTextError",
    "PdfTextExtractor",
    "engine_version",
    "recognized",
]

ENGINE: Final = "pdf-text-layer"
REVISION: Final = "1"  # of our assembly of the pages; the library version comes with it
MAX_TEXT_CHARS: Final = 500_000
PAGE_SEPARATOR: Final = "\n\n"


class PdfTextError(Exception):
    """A PDF whose text cannot be read: `encrypted`, `unreadable`, `timeout`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class ExtractedPdf:
    library_version: str
    pages: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PdfText:
    text: str
    truncated: bool


class PdfTextExtractor(Protocol):
    @property
    def library_version(self) -> str: ...

    async def extract(self, pdf: bytes, *, max_chars: int) -> ExtractedPdf:
        """The text of each page; stops once `max_chars` are read. Raises `PdfTextError`."""
        ...


def engine_version(library_version: str) -> str:
    """The version of a run: a new library or a new assembly is a new run (`uq_page_text_run`)."""
    return f"pypdf-{library_version}/{REVISION}"


def recognized(pages: Sequence[str], *, limit: int = MAX_TEXT_CHARS) -> PdfText | None:
    """The text of the pages joined, `None` if the PDF has no text layer (a scan)."""
    kept = [page.strip() for page in pages if page.strip()]
    if not kept:
        return None
    joined = PAGE_SEPARATOR.join(kept)
    if len(joined) <= limit:
        return PdfText(joined, False)
    return PdfText(joined[:limit].rstrip(), True)
