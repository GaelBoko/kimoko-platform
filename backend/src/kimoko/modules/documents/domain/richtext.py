"""Rich text of a `text` block: a ProseMirror document (SEC-11, SECURITY_MODEL.md §13.1; pure).

The server accepts a closed schema (nodes, marks, attributes), at most 64 levels and 10 000 nodes,
and computes `text_plain` itself: it is never taken from the client. Anything outside the schema is
refused rather than dropped, so what is stored is exactly what the author saw.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Final

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

__all__ = ["MAX_DEPTH", "MAX_NODES", "plain_text", "valid_string"]

MAX_DEPTH: Final = 64
MAX_NODES: Final = 10_000
_MAX_MARKS: Final = 8
_MAX_HREF: Final = 2048

_Check = Callable[[object], bool]


def valid_string(value: str) -> bool:
    """What PostgreSQL stores: no NUL, no lone surrogate."""
    if "\x00" in value:
        return False
    try:
        value.encode()
    except UnicodeEncodeError:
        return False
    return True


def _text_or_none(limit: int) -> _Check:
    return lambda v: v is None or (isinstance(v, str) and len(v) <= limit and valid_string(v))


def _integer(low: int, high: int) -> _Check:
    return lambda v: type(v) is int and low <= v <= high


def _href(value: object) -> bool:
    """Never `javascript:` or `data:`; control characters would hide a scheme."""
    return (
        isinstance(value, str)
        and len(value) <= _MAX_HREF
        and re.fullmatch(r"(?i:https?://|mailto:)[^\x00-\x20\x7f]+", value) is not None
        and valid_string(value)
    )


_CODE_LANGUAGE: Final = re.compile(r"[A-Za-z0-9+#.-]{0,32}")

# Node type -> allowed attributes. The set of nodes of the TipTap starter kit.
_NODES: Final[Mapping[str, Mapping[str, _Check]]] = {
    "doc": {},
    "paragraph": {},
    "text": {},
    "heading": {"level": _integer(1, 6)},
    "blockquote": {},
    "bulletList": {},
    "orderedList": {
        "start": _integer(0, 1_000_000),
        "type": lambda v: v in (None, "1", "a", "A", "i", "I"),
    },
    "listItem": {},
    "codeBlock": {
        "language": lambda v: (
            v is None or (isinstance(v, str) and _CODE_LANGUAGE.fullmatch(v) is not None)
        )
    },
    "horizontalRule": {},
    "hardBreak": {},
}
_MARKS: Final[Mapping[str, Mapping[str, _Check]]] = {
    "bold": {},
    "italic": {},
    "strike": {},
    "underline": {},
    "code": {},
    "link": {
        "href": _href,
        "target": lambda v: v in (None, "_blank"),
        "rel": _text_or_none(100),
        "class": lambda v: v is None,
        "title": _text_or_none(500),
    },
}
_LEAVES: Final = frozenset({"text", "horizontalRule", "hardBreak"})
_TEXT_BLOCKS: Final = frozenset({"paragraph", "heading", "codeBlock"})


def _invalid(code: str = "INVALID") -> KimokoError:
    return KimokoError(
        ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("text_content", code, "invalid")]
    )


def _check_attributes(item: Mapping[str, object], allowed: Mapping[str, _Check]) -> None:
    attributes = item.get("attrs", {})
    if not isinstance(attributes, Mapping):
        raise _invalid()
    for name, value in attributes.items():
        check = allowed.get(name)
        if check is None or not check(value):
            raise _invalid()


def _check_marks(marks: object) -> None:
    if not isinstance(marks, list) or len(marks) > _MAX_MARKS:
        raise _invalid()
    for mark in marks:
        if not isinstance(mark, Mapping) or not set(mark) <= {"type", "attrs"}:
            raise _invalid()
        kind = mark.get("type")
        if not isinstance(kind, str) or kind not in _MARKS:
            raise _invalid("MARK_NOT_ALLOWED")
        _check_attributes(mark, _MARKS[kind])
        if kind == "link" and "href" not in mark.get("attrs", {}):
            raise _invalid()


def plain_text(content: object) -> str:
    """Validate a ProseMirror document and return its plain text, one line per block of text."""
    pieces: list[str] = []
    nodes = 0

    def walk(node: object, depth: int) -> None:
        nonlocal nodes
        nodes += 1
        if depth > MAX_DEPTH:
            raise _invalid("TOO_DEEP")
        if nodes > MAX_NODES:
            raise _invalid("TOO_MANY_NODES")
        if not isinstance(node, Mapping) or not set(node) <= {
            "type",
            "attrs",
            "content",
            "text",
            "marks",
        }:
            raise _invalid()
        kind = node.get("type")
        if not isinstance(kind, str) or kind not in _NODES or (kind == "doc") != (depth == 1):
            raise _invalid("NODE_NOT_ALLOWED")
        _check_attributes(node, _NODES[kind])
        if "marks" in node:
            _check_marks(node["marks"])
        if kind == "text":
            value = node.get("text")
            if not isinstance(value, str) or not value or not valid_string(value):
                raise _invalid()
            pieces.append(value)
        elif "text" in node:
            raise _invalid()
        children = node.get("content", [])
        if not isinstance(children, list) or (children and kind in _LEAVES):
            raise _invalid()
        for child in children:
            walk(child, depth + 1)
        if kind == "hardBreak" or kind in _TEXT_BLOCKS:
            pieces.append("\n")

    walk(content, 1)
    return "".join(pieces).strip("\n")
