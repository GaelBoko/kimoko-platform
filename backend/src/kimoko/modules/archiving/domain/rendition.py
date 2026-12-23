"""Archivable representation of a page: inputs, ports and errors (R5, ADR 0029; pure).

The representation is always a PDF/A-3b: text and images are shown, a PDF block is attached as it
was uploaded, an audio block is described by its caption and its fingerprint. Neither the number
nor the archiving date is printed: the number is only known at archiving, and the preview must be
exactly what is sealed (ADR 0029, decision 3).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Final, Literal, Protocol

__all__ = [
    "BLOCK_TYPES",
    "PageLabels",
    "PdfaRenderer",
    "PdfaValidator",
    "Rendition",
    "RenditionBlock",
    "RenditionError",
    "RenditionFile",
    "RenditionPage",
    "ValidationOutcome",
    "ValidationReport",
]

BLOCK_TYPES: Final = frozenset({"text", "image", "pdf", "audio"})

ValidationOutcome = Literal["passed", "failed", "error"]


class RenditionError(Exception):
    """The page cannot be rendered. `code` is stable and never carries documentary content."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class RenditionFile:
    """A clean file of a block, already decrypted by the caller."""

    media_type: str
    sha256: str
    size_bytes: int
    content: bytes = field(repr=False)


@dataclass(frozen=True, slots=True)
class RenditionBlock:
    position: int
    type: str
    language: str
    caption: str | None = None
    text_content: Mapping[str, object] | None = None  # ProseMirror, `text` blocks
    file: RenditionFile | None = None  # `image`, `pdf` and `audio` blocks


@dataclass(frozen=True, slots=True)
class RenditionPage:
    title: str
    language: str
    date_start: date | None
    date_end: date | None
    date_precision: str  # `day`, `month`, `year`, `decade`, `undated`
    author_label: str | None
    section_label: str | None
    blocks: tuple[RenditionBlock, ...]
    # « Extrait — blocs publiés »: the partial public copy only (E11.2c2, ADR 0070); never set by
    # the archiving, so a sealed page renders exactly as before.
    excerpt: str | None = None


@dataclass(frozen=True, slots=True)
class PageLabels:
    """Words printed on the page, in the language of the organisation (H-16)."""

    undated: str
    pdf_attached: str
    audio_file: str
    sha256: str
    media_type: str
    size: str


@dataclass(frozen=True, slots=True)
class Rendition:
    pdf: bytes = field(repr=False)
    page_count: int  # pages of the PDF, counted by the renderer


@dataclass(frozen=True, slots=True)
class ValidationReport:
    """`passed` is the only success (INV-11): a validator that could not decide is `error`."""

    outcome: ValidationOutcome
    flavour: str
    detail: str | None = None

    @property
    def is_valid(self) -> bool:
        return self.outcome == "passed"


class PdfaRenderer(Protocol):
    async def render(self, page: RenditionPage, labels: PageLabels) -> bytes:
        """The PDF/A-3b of the page. Raises `RenditionError`."""
        ...

    async def render_counted(self, page: RenditionPage, labels: PageLabels) -> Rendition:
        """The same, with the number of pages the renderer laid out."""
        ...


class PdfaValidator(Protocol):
    async def validate(self, pdf: bytes) -> ValidationReport: ...
