"""The query text and the snippet of the public search (API_SPECIFICATION.md §10.1; E11.4c).

The same rules as the private search (§9.10), kept here because `public_api` never imports
`kimoko.modules` (`public-api-isolation`). The database marks the matches with two private-use
characters; the snippet is the text escaped, the marks turned into `<mark>`, the only tag it holds.
"""

from __future__ import annotations

import html
from typing import Final

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

__all__ = ["MARK_END", "MARK_START", "MAX_QUERY_CHARS", "render_snippet", "validate_query"]

MAX_QUERY_CHARS: Final = 200
MARK_START: Final = "\ue000"
MARK_END: Final = "\ue001"


def validate_query(raw: str) -> str:
    """The query, trimmed; empty or longer than 200 characters is `VALIDATION_ERROR` on `q`."""
    query = raw.strip()
    if not query or len(query) > MAX_QUERY_CHARS:
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("q", "INVALID", "invalid")]
        )
    return query


def render_snippet(marked: str) -> str:
    """Escape the text, then keep the database marks as `<mark>`: nothing else is ever a tag.

    The query drops any mark character already in the published text before marking it, so
    only the database's marks become tags.
    """
    escaped = html.escape(marked, quote=True)
    return escaped.replace(MARK_START, "<mark>").replace(MARK_END, "</mark>")
