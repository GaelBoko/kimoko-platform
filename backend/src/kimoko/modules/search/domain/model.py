"""The private search, without I/O (E9.1; ARCHITECTURE.md §14; R21, INV-4).

The types of the one interface (`services.backend.SearchBackend`) the phase 2 hybrid backend and a
later OpenSearch one keep.
"""

from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

__all__ = [
    "MARK_END",
    "MARK_START",
    "BlockKind",
    "Highlight",
    "RankPosition",
    "SearchFilters",
    "SearchHit",
    "SearchPage",
    "SearchRequest",
    "SearchState",
    "highlights_of",
    "render_snippet",
    "validate_text",
]

MAX_QUERY_CHARS = 200
MAX_HIGHLIGHTS = 50
# Private-use characters: the database marks the matches with them, then `render_snippet` escapes
# the text and turns them into `<mark>`, the only tag a snippet holds (API_SPECIFICATION.md §9.10).
MARK_START = ""
MARK_END = ""


class SearchState(StrEnum):
    ARCHIVED = "archived"
    DRAFT = "draft"
    ALL = "all"


class BlockKind(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    PDF = "pdf"
    AUDIO = "audio"


@dataclass(frozen=True, slots=True)
class SearchFilters:
    document_id: UUID | None = None
    date_from: date | None = None  # pages whose own period overlaps [from, to]
    date_to: date | None = None
    block_type: BlockKind | None = None
    state: SearchState = SearchState.ARCHIVED


@dataclass(frozen=True, slots=True)
class RankPosition:
    """Where the previous page of results stopped: the keyset of the ranking."""

    score: float
    page_id: UUID


@dataclass(frozen=True, slots=True)
class SearchRequest:
    text: str
    filters: SearchFilters
    limit: int
    after: RankPosition | None = None


@dataclass(frozen=True, slots=True)
class Highlight:
    block_id: UUID
    word_start: int  # index of the first matching word in the text of the block
    word_end: int  # exclusive


@dataclass(frozen=True, slots=True)
class SearchHit:
    page_id: UUID
    document_id: UUID
    document_title: str
    page_state: str  # `archived` or `draft`; a draft has no number (R1)
    page_number: int | None
    page_title: str
    archived_at: datetime | None
    block_id: UUID
    snippet: str  # sanitised HTML holding `<mark>` only
    highlights: tuple[Highlight, ...]
    score: float


@dataclass(frozen=True, slots=True)
class SearchPage:
    items: tuple[SearchHit, ...]
    next_after: RankPosition | None
    total_estimate: int  # pages matching, counted inside the rights filter (INV-4, INV-9)


def validate_text(raw: str) -> str:
    """The query, trimmed; empty or longer than 200 characters is `VALIDATION_ERROR`."""
    text = raw.strip()
    if not text or len(text) > MAX_QUERY_CHARS:
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("q", "INVALID", "invalid")]
        )
    return text


def render_snippet(marked: str) -> str:
    """Escape the text, then keep the database marks as `<mark>`: nothing else is ever a tag."""
    escaped = html.escape(marked, quote=True)
    return escaped.replace(MARK_START, "<mark>").replace(MARK_END, "</mark>")


def highlights_of(block_id: UUID, marked_text: str) -> tuple[Highlight, ...]:
    """The word ranges of the matches, from the whole text marked by the database.

    Words are the whitespace-separated words of the original text (marks added no space), so the
    indexes serve the viewer as they are. Adjacent marked words make one range.
    """
    ranges: list[tuple[int, int]] = []
    inside = False
    start = 0
    for index, token in enumerate(marked_text.split()):
        opens = MARK_START in token
        closes = MARK_END in token
        if opens and not inside:
            inside, start = True, index
        elif not opens and not inside:
            continue
        if closes and token.rfind(MARK_END) > token.rfind(MARK_START):
            inside = False
            if ranges and ranges[-1][1] == start:
                ranges[-1] = (ranges[-1][0], index + 1)
            else:
                ranges.append((start, index + 1))
    if inside:  # an unclosed mark cannot happen; keep what is known
        ranges.append((start, len(marked_text.split())))
    return tuple(Highlight(block_id, a, b) for a, b in ranges[:MAX_HIGHLIGHTS])
