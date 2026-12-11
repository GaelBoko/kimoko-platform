"""Rules of the grouped archiving (H-07, API-13). Pure."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise
from typing import Final

__all__ = ["BULK_SETTING", "MAX_PAGES", "in_display_order"]

MAX_PAGES: Final = 50  # API-13: the duration of a request is bounded
BULK_SETTING: Final = "archiving.allow_bulk_archive"  # DOMAIN_MODEL §14, default: allowed


def in_display_order(pages: Sequence[tuple[bool, int]]) -> bool:
    """`pages`: (is a draft, number or rank among the drafts) of each page of the selection.

    The screen shows the archived pages by number, then the drafts by position: the selection
    must follow that order, gaps allowed, no page twice (ADR 0036)."""
    return all(before < after for before, after in pairwise(pages))
