"""What the public copy of an archived page contains (E11.2b; DOMAIN_MODEL.md §9.13; R16, R18;
INV-3, INV-8, INV-12; H-18; ADR 0068). Pure.

The publisher (E11.3) reads a snapshot of each covered page and the resolution of the scope
(`scope.resolve_scope`), then asks this module what goes public:

- The kept blocks of the page, in position order: blocks outside the scope or excluded are absent.
- INV-12, a second time: a kept block whose sensitivity is `sacred` or `restricted` refuses the
  whole page (`SACRED_NOT_PUBLISHABLE`). It is not silently dropped, so that a hole in the first
  check (the scope) never goes unnoticed. Likewise a page that is not archived refuses
  (`SCOPE_NOT_ARCHIVED`, INV-3).
- `is_partial`: at least one block of the page is not published (« Extrait — blocs publiés »);
  otherwise the whole page is published and E11.2c reuses its archived file (R16).
- `is_unsourced` (INV-8): the block has no source; `unsourced_accepted` does not remove it.
- The public text: the current recognized text of the kept blocks only (as the private index of
  E9, captions excluded), joined by a blank line.
- The public word positions: for each kept block with text and positions, an allow-list of keys
  (`t`, `b`, `o`, `s`, `e`, and `page`, `width`, `height` for a page of pixels); the engine, its
  version and the confidences are left out. Offsets stay relative to the block; the block carries
  its offset in the public text.
- The public identifier `{org_slug}/{doc_slug}/p/{number}` (H-18). The citation text itself is
  translated by `documents.api.citation_text` in the service (a domain never imports `core.i18n`).

A page whose blocks are all left out has no public copy (`None`): nothing would be shown.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.publication.domain.scope import NEVER_PUBLISHED_SENSITIVITIES

__all__ = [
    "PUBLIC_POSITIONS_VERSION",
    "TEXT_SEPARATOR",
    "CopyBlock",
    "CopyPage",
    "PageCopy",
    "PublicBlock",
    "public_identifier",
    "select_page_copy",
    "select_publication_copies",
]

PUBLIC_POSITIONS_VERSION: Final = 1
TEXT_SEPARATOR: Final = "\n\n"
_ARCHIVED: Final = "archived"
# The CHECK constraints of `app.organization.slug` and `app.document.slug` (DATABASE_DESIGN.md).
_ORG_SLUG: Final = re.compile(r"^[a-z0-9-]{2,64}$")
_DOC_SLUG: Final = re.compile(r"^[a-z0-9-]{2,96}$")
_PIXEL: Final = "pixel"
_SECOND: Final = "second"


@dataclass(frozen=True, slots=True)
class CopyBlock:
    id: UUID
    position: int
    block_type: str
    sensitivity: str
    source_count: int
    text: str | None = None  # current `page_text.plain_text` of the block
    positions: Mapping[str, object] | None = None  # its `word_positions` document, parsed


@dataclass(frozen=True, slots=True)
class CopyPage:
    id: UUID
    number: int
    state: str  # `page_state`
    blocks: tuple[CopyBlock, ...]


@dataclass(frozen=True, slots=True)
class PublicBlock:
    id: UUID  # the private block: the publisher gives the public row its own id
    position: int
    block_type: str
    is_unsourced: bool  # INV-8


@dataclass(frozen=True, slots=True)
class PageCopy:
    page_id: UUID
    number: int  # the archived number, never renumbered (R6)
    is_partial: bool
    blocks: tuple[PublicBlock, ...]
    public_text: str
    word_positions: dict[str, object] | None


def public_identifier(org_slug: str, doc_slug: str, number: int) -> str:
    """`{org_slug}/{doc_slug}/p/{number}` (H-18); `ValueError` on a slug or number out of rule."""
    if not _ORG_SLUG.fullmatch(org_slug):
        raise ValueError("invalid organization slug")
    if not _DOC_SLUG.fullmatch(doc_slug):
        raise ValueError("invalid document slug")
    if isinstance(number, bool) or number <= 0:
        raise ValueError("invalid page number")
    return f"{org_slug}/{doc_slug}/p/{number}"


def select_page_copy(page: CopyPage, published_block_ids: Collection[UUID]) -> PageCopy | None:
    """The public copy of `page`, from the blocks the scope keeps (`ScopeResolution.block_ids`,
    other pages' blocks ignored). `None` if no block of the page is kept."""
    if page.state != _ARCHIVED:
        raise KimokoError(
            ErrorCode.SCOPE_NOT_ARCHIVED, extensions={"page_ids": [str(page.id)], "block_ids": []}
        )
    ordered = sorted(page.blocks, key=lambda block: block.position)
    kept = [block for block in ordered if block.id in published_block_ids]
    forbidden = sorted(
        str(block.id) for block in kept if block.sensitivity in NEVER_PUBLISHED_SENSITIVITIES
    )
    if forbidden:  # INV-12, second check
        raise KimokoError(ErrorCode.SACRED_NOT_PUBLISHABLE, extensions={"block_ids": forbidden})
    if not kept:
        return None

    texts: list[str] = []
    positions: list[dict[str, object]] = []
    length = 0
    for block in kept:
        if not block.text:
            continue
        offset = length + (len(TEXT_SEPARATOR) if texts else 0)
        texts.append(block.text)
        length = offset + len(block.text)
        if block.positions is not None:
            positions.append(
                {"position": block.position, "offset": offset, **_public_positions(block.positions)}
            )
    return PageCopy(
        page_id=page.id,
        number=page.number,
        is_partial=len(kept) < len(ordered),
        blocks=tuple(
            PublicBlock(b.id, b.position, b.block_type, is_unsourced=b.source_count == 0)
            for b in kept
        ),
        public_text=TEXT_SEPARATOR.join(texts),
        word_positions=(
            {"version": PUBLIC_POSITIONS_VERSION, "blocks": positions} if positions else None
        ),
    )


def select_publication_copies(
    pages: Iterable[CopyPage], page_ids: Sequence[UUID], published_block_ids: Collection[UUID]
) -> tuple[PageCopy, ...]:
    """The copies of the covered pages (`ScopeResolution.page_ids`), in that order; a page without
    any kept block has none. A covered page missing from `pages` is the caller's error."""
    by_id = {page.id: page for page in pages}
    kept = frozenset(published_block_ids)
    copies = (select_page_copy(by_id[page_id], kept) for page_id in page_ids)
    return tuple(copy for copy in copies if copy is not None)


def _public_positions(document: Mapping[str, object]) -> dict[str, object]:
    """The allow-listed part of a `word_positions` document (ADR 0041, 0042); `ValueError` on an
    unknown shape, so that the publisher fails rather than publishes what it does not know."""
    unit = document.get("unit")
    if unit == _PIXEL:
        return {"unit": _PIXEL, "pages": [_pixel_page(page) for page in _list(document, "pages")]}
    if unit == _SECOND:
        return {"unit": _SECOND, "words": [_word(word) for word in _list(document, "words")]}
    raise ValueError("unknown word positions unit")


def _pixel_page(page: object) -> dict[str, object]:
    entry = _mapping(page)
    return {
        "page": _int(entry, "page"),
        "width": _int(entry, "width"),
        "height": _int(entry, "height"),
        "words": [_word(word) for word in _list(entry, "words")],
    }


def _word(word: object) -> dict[str, object]:
    entry = _mapping(word)
    text = entry.get("t")
    if not isinstance(text, str):
        raise ValueError("word without text")
    out: dict[str, object] = {"t": text, "o": _int(entry, "o")}
    if "b" in entry:
        box = entry["b"]
        if not isinstance(box, list) or len(box) != 4 or not all(_is_int(v) for v in box):
            raise ValueError("invalid word box")
        out["b"] = list(box)
    for key in ("s", "e"):
        if key in entry:
            value = entry[key]
            if not _is_number(value):
                raise ValueError("invalid word time")
            out[key] = value
    return out


def _mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError("word positions entry is not an object")
    return value


def _list(entry: Mapping[str, object], key: str) -> list[object]:
    value = entry.get(key)
    if not isinstance(value, list):
        raise ValueError(f"word positions without {key}")
    return value


def _int(entry: Mapping[str, object], key: str) -> int:
    value = entry.get(key)
    if not _is_int(value):
        raise ValueError(f"word positions without integer {key}")
    assert isinstance(value, int)
    return value


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)
