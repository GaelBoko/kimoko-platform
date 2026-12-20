"""The pure side of the private search (E9.1): the query, the snippet and the highlights."""

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.search.domain.model import (
    MARK_END,
    MARK_START,
    highlights_of,
    render_snippet,
    validate_text,
)

BLOCK = UUID("0193a1b2-0000-7000-8000-000000000001")


def _mark(word: str) -> str:
    return f"{MARK_START}{word}{MARK_END}"


@pytest.mark.parametrize("raw", ["", "   ", "x" * 201])
def test_an_empty_or_too_long_query_is_refused(raw: str) -> None:
    with pytest.raises(KimokoError) as refused:
        validate_text(raw)
    assert refused.value.code is ErrorCode.VALIDATION_ERROR


def test_the_query_is_trimmed() -> None:
    assert validate_text("  marché  ") == "marché"
    assert validate_text("x" * 200) == "x" * 200


def test_the_snippet_keeps_the_marks_and_escapes_everything_else() -> None:
    marked = f"<script>alert(1)</script> le {_mark('marché')} & l'école"

    assert render_snippet(marked) == (
        "&lt;script&gt;alert(1)&lt;/script&gt; le <mark>marché</mark> &amp; l&#x27;école"
    )


def test_a_snippet_without_match_holds_no_tag() -> None:
    assert "<" not in render_snippet("a < b")


def test_highlights_are_word_ranges_of_the_original_text() -> None:
    text = f"le {_mark('marché')} se tenait {_mark('chaque')} {_mark('samedi')}, tôt"

    found = highlights_of(BLOCK, text)

    assert [(h.word_start, h.word_end) for h in found] == [(1, 2), (4, 6)]
    assert {h.block_id for h in found} == {BLOCK}


def test_a_phrase_over_several_words_is_one_range() -> None:
    text = f"un {MARK_START}vieux marché{MARK_END} ferme"

    assert [(h.word_start, h.word_end) for h in highlights_of(BLOCK, text)] == [(1, 3)]


def test_a_text_without_match_has_no_highlight() -> None:
    assert highlights_of(BLOCK, "rien à voir") == ()


def test_highlights_are_capped() -> None:
    text = " ".join(_mark("a") + " b" for _ in range(80))

    assert len(highlights_of(BLOCK, text)) == 50
