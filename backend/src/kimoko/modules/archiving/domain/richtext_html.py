"""ProseMirror document to escaped HTML, for the archivable representation (pure).

The document was validated against the closed schema when it was written (`documents`, SEC-11).
It is nevertheless never trusted here: every text is escaped, and a node or mark outside the schema
is refused rather than dropped, because what is sealed must be exactly what the author saw.
A link is printed as its text followed by its address: a printed page has nothing to click.
"""

from __future__ import annotations

from collections.abc import Mapping
from html import escape
from typing import Final

from kimoko.modules.archiving.domain.rendition import RenditionError

__all__ = ["to_html"]

_MAX_DEPTH: Final = 64
_MARK_TAGS: Final = {
    "bold": "strong",
    "italic": "em",
    "strike": "s",
    "underline": "u",
    "code": "code",
}
_NODE_TAGS: Final = {
    "paragraph": "p",
    "blockquote": "blockquote",
    "bulletList": "ul",
    "listItem": "li",
    "codeBlock": "pre",
}
_ORDERED_TYPES: Final = frozenset({"1", "a", "A", "i", "I"})


def _invalid() -> RenditionError:
    return RenditionError("richtext_invalid")


def _attributes(node: Mapping[str, object]) -> Mapping[str, object]:
    attributes = node.get("attrs", {})
    if not isinstance(attributes, Mapping):
        raise _invalid()
    return attributes


def _text(node: Mapping[str, object]) -> str:
    value = node.get("text")
    if not isinstance(value, str):
        raise _invalid()
    html = escape(value)
    marks = node.get("marks", [])
    if not isinstance(marks, list):
        raise _invalid()
    suffix = ""
    for mark in marks:
        if not isinstance(mark, Mapping):
            raise _invalid()
        kind = mark.get("type")
        if kind in _MARK_TAGS:
            tag = _MARK_TAGS[str(kind)]
            html = f"<{tag}>{html}</{tag}>"
        elif kind == "link":
            href = _attributes(mark).get("href")
            if not isinstance(href, str):
                raise _invalid()
            suffix += f' <span class="url">({escape(href)})</span>'
        else:
            raise _invalid()
    return html + suffix


def _children(node: Mapping[str, object], depth: int) -> str:
    children = node.get("content", [])
    if not isinstance(children, list):
        raise _invalid()
    return "".join(_node(child, depth + 1) for child in children)


def _node(node: object, depth: int) -> str:
    if depth > _MAX_DEPTH or not isinstance(node, Mapping):
        raise _invalid()
    kind = node.get("type")
    if kind == "text":
        return _text(node)
    if kind == "hardBreak":
        return "<br>"
    if kind == "horizontalRule":
        return "<hr>"
    if kind == "heading":
        level = _attributes(node).get("level")
        if type(level) is not int or not 1 <= level <= 6:
            raise _invalid()
        return f"<h{level}>{_children(node, depth)}</h{level}>"
    if kind == "orderedList":
        attributes = _attributes(node)
        start, kind_attr = attributes.get("start"), attributes.get("type")
        extra = ""
        if start is not None:
            if type(start) is not int:
                raise _invalid()
            extra += f' start="{start}"'
        if kind_attr is not None:
            if kind_attr not in _ORDERED_TYPES:
                raise _invalid()
            extra += f' type="{kind_attr}"'
        return f"<ol{extra}>{_children(node, depth)}</ol>"
    if kind == "doc":
        return _children(node, depth)
    if isinstance(kind, str) and kind in _NODE_TAGS:
        tag = _NODE_TAGS[kind]
        return f"<{tag}>{_children(node, depth)}</{tag}>"
    raise _invalid()


def to_html(document: Mapping[str, object]) -> str:
    if document.get("type") != "doc":
        raise _invalid()
    return _node(document, 1)
