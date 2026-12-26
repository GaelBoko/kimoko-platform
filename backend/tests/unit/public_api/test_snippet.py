"""The query text and the snippet of the public search (E11.4c; ADR 0076)."""

from __future__ import annotations

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.public_api.snippet import MARK_END, MARK_START, render_snippet, validate_query


def test_the_query_is_trimmed():
    assert validate_query("  marché  ") == "marché"
    assert validate_query("a" * 200) == "a" * 200


@pytest.mark.parametrize("raw", ["", "   ", "a" * 201])
def test_an_empty_or_long_query_is_a_validation_error_on_q(raw):
    with pytest.raises(KimokoError) as caught:
        validate_query(raw)
    assert caught.value.code is ErrorCode.VALIDATION_ERROR
    assert [error.field for error in caught.value.field_errors] == ["q"]


def test_only_the_database_marks_become_tags():
    marked = f'<script>alert("x")</script> & {MARK_START}marché{MARK_END}'
    assert render_snippet(marked) == (
        "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; <mark>marché</mark>"
    )
