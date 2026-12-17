"""Assembly of the text layer of a PDF (E6.1b; ADR 0040): pure."""

from __future__ import annotations

from kimoko.modules.ingestion.domain.pdf_text import (
    MAX_TEXT_CHARS,
    engine_version,
    recognized,
)


def test_the_pages_are_joined_in_order_without_blank_ones():
    found = recognized(["  Page un ", "", "\n", "Page trois\n"])
    assert found is not None
    assert (found.text, found.truncated) == ("Page un\n\nPage trois", False)


def test_a_pdf_with_no_text_layer_gives_nothing():
    assert recognized([]) is None
    assert recognized(["", "  \n", "\t"]) is None


def test_a_text_over_the_limit_is_cut_and_says_so():
    found = recognized(["a" * 30, "b" * 30], limit=40)
    assert found is not None
    assert (len(found.text), found.truncated) == (40, True)
    assert found.text.startswith("a" * 30)


def test_a_text_at_the_limit_is_kept_whole():
    found = recognized(["x" * MAX_TEXT_CHARS])
    assert found is not None
    assert (len(found.text), found.truncated) == (MAX_TEXT_CHARS, False)


def test_a_new_library_is_a_new_run():
    assert engine_version("7.3.1") == "pypdf-7.3.1/1"
    assert engine_version("7.4.0") != engine_version("7.3.1")
