"""HTTP schemas of the private search (API_SPECIFICATION.md §9.10, E9.2)."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel

from kimoko.modules.documents.api import CitationOut

__all__ = ["HighlightOut", "SearchDocumentOut", "SearchHitOut", "SearchOut"]


class SearchDocumentOut(BaseModel):
    id: UUID
    title: str


class HighlightOut(BaseModel):
    block_id: UUID
    word_start: int
    word_end: int  # exclusive


class SearchHitOut(BaseModel):
    page_id: UUID
    document: SearchDocumentOut
    page_number: int | None  # `null` for a draft (R1)
    page_state: str
    page_title: str
    snippet: str  # sanitised HTML holding `<mark>` only
    highlights: list[HighlightOut]
    score: float
    citation: CitationOut | None  # `null` for a draft: nothing to cite until it is archived


class SearchOut(BaseModel):
    items: list[SearchHitOut]
    next_cursor: str | None
    total_estimate: int
