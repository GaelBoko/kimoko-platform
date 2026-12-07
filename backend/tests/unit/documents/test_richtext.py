"""Rich text of a block: closed schema, limits and server-side plain text (E4.4a; SEC-11)."""

from __future__ import annotations

from typing import Any

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.documents.domain.richtext import MAX_DEPTH, MAX_NODES, plain_text


def _doc(*content: Any) -> dict[str, Any]:
    return {"type": "doc", "content": list(content)}


def _text(value: str, *marks: Any) -> dict[str, Any]:
    node: dict[str, Any] = {"type": "text", "text": value}
    if marks:
        node["marks"] = list(marks)
    return node


def _paragraph(*content: Any) -> dict[str, Any]:
    return {"type": "paragraph", "content": list(content)}


def _code(content: object) -> str:
    with pytest.raises(KimokoError) as refused:
        plain_text(content)
    assert refused.value.code is ErrorCode.VALIDATION_ERROR
    return refused.value.field_errors[0].code


def test_plain_text_keeps_one_line_per_block() -> None:
    content = _doc(
        {"type": "heading", "attrs": {"level": 2}, "content": [_text("Le marché")]},
        _paragraph(_text("Un "), _text("samedi", {"type": "bold"}), {"type": "hardBreak"},
                   _text("matin")),
        {"type": "bulletList", "content": [{"type": "listItem", "content": [
            _paragraph(_text("manioc"))]}]},
    )  # fmt: skip
    assert plain_text(content) == "Le marché\nUn samedi\nmatin\nmanioc"


def test_empty_document() -> None:
    assert plain_text(_doc()) == ""
    assert plain_text(_doc({"type": "paragraph"})) == ""


@pytest.mark.parametrize("href", ["https://example.org/a", "HTTP://example.org", "mailto:a@b.cg"])
def test_web_and_mail_links(href: str) -> None:
    link = {"type": "link", "attrs": {"href": href, "target": "_blank", "rel": "noopener"}}
    assert plain_text(_doc(_paragraph(_text("ici", link)))) == "ici"


@pytest.mark.parametrize(
    "href",
    ["javascript:alert(1)", "data:text/html,x", " https://example.org", "java\tscript:x", "/a", 3],
)
def test_other_links_are_refused(href: object) -> None:
    link = {"type": "link", "attrs": {"href": href}}
    assert _code(_doc(_paragraph(_text("ici", link)))) == "INVALID"


@pytest.mark.parametrize(
    "content",
    [
        None,
        [],
        {"type": "paragraph"},
        _doc({"type": "iframe"}),
        _doc(_doc()),
        _doc({"type": "paragraph", "onclick": "x"}),
        _doc({"type": "paragraph", "attrs": {"style": "x"}}),
        _doc({"type": "heading", "attrs": {"level": 7}}),
        _doc(_paragraph(_text("x", {"type": "textStyle"}))),
        _doc(_paragraph(_text("x", {"type": "link"}))),
        _doc(_paragraph(_text(""))),
        _doc(_paragraph(_text("a\x00b"))),
        _doc(_paragraph(_text("\ud800"))),
        _doc({"type": "hardBreak", "content": [_text("x")]}),
        _doc({"type": "paragraph", "text": "x"}),
    ],
)
def test_outside_the_schema_is_refused(content: object) -> None:
    _code(content)


def _nested(levels: int) -> dict[str, Any]:
    """A document of exactly `levels` levels."""
    node: dict[str, Any] = {"type": "paragraph"}
    for _ in range(levels - 2):
        node = {"type": "blockquote", "content": [node]}
    return _doc(node)


def test_depth_limit() -> None:
    assert plain_text(_nested(MAX_DEPTH)) == ""
    assert _code(_nested(MAX_DEPTH + 1)) == "TOO_DEEP"
    assert _code(_nested(5000)) == "TOO_DEEP"  # refused before the stack is at risk


def test_node_limit() -> None:
    assert plain_text(_doc(*[{"type": "horizontalRule"}] * (MAX_NODES - 1))) == ""
    assert _code(_doc(*[{"type": "horizontalRule"}] * MAX_NODES)) == "TOO_MANY_NODES"
