"""Resolution of the scope of a publication request (E10.2a; API_SPECIFICATION.md §9.6, API-14;
INV-3, INV-12; R14). Pure.

The stored scope is what the author asked for: a list of items. The resolution says which pages
and blocks it covers *today*, from the state of the document; it is recomputed at each read, never
stored (the pages added later belong to E10.3 and E11, H-03).

Rules:

- A `document` item covers every archived page of the document, and every block of those pages.
- A `page` or `block` item that is not `excluded` *restricts*: as soon as one exists, the scope is
  exactly those pages (with all their blocks) and those blocks (alone), the `document` item only
  naming the target. A block item does not bring the rest of its page.
- An `excluded` item removes its page (and so its blocks) or its block from the result.
- Only archived content is published (INV-3). A page or a block of a page that is not archived,
  named *explicitly* (excluded or not, as the database), raises `SCOPE_NOT_ARCHIVED` with the list.
  Under a `document` item, drafts and withdrawn pages are simply not covered.
- A block whose sensitivity is `sacred` or `restricted` is never published (INV-12, API-14). Reached
  through a page or the document, it is left out and counted in the warnings; named explicitly
  (a non-excluded `block` item), it raises `SACRED_NOT_PUBLISHABLE` with the list.
- Warnings, computed here and stored nowhere: `UNSOURCED_BLOCKS` (kept blocks without a source,
  INV-8: they will show « Non sourcé ») and `SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final
from uuid import UUID

from kimoko.core.errors import ErrorCode, KimokoError

__all__ = [
    "NEVER_PUBLISHED_SENSITIVITIES",
    "ScopeBlock",
    "ScopeItem",
    "ScopeItemType",
    "ScopePage",
    "ScopeResolution",
    "ScopeWarning",
    "resolve_scope",
]

# INV-12, API-14: read directly from the contract.
NEVER_PUBLISHED_SENSITIVITIES: Final = frozenset({"sacred", "restricted"})
_ARCHIVED: Final = "archived"


class ScopeItemType(StrEnum):
    DOCUMENT = "document"
    PAGE = "page"
    BLOCK = "block"


class ScopeWarning(StrEnum):
    UNSOURCED_BLOCKS = "UNSOURCED_BLOCKS"
    SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT = "SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT"


@dataclass(frozen=True, slots=True)
class ScopeItem:
    item_type: ScopeItemType
    page_id: UUID | None = None
    block_id: UUID | None = None
    excluded: bool = False


@dataclass(frozen=True, slots=True)
class ScopePage:
    id: UUID
    state: str  # `page_state`: draft | archived | withdrawn


@dataclass(frozen=True, slots=True)
class ScopeBlock:
    id: UUID
    page_id: UUID
    sensitivity: str
    unsourced: bool


@dataclass(frozen=True, slots=True)
class ScopeResolution:
    page_ids: tuple[UUID, ...]  # covered archived pages, in catalog order
    block_ids: tuple[UUID, ...]  # kept blocks, in catalog order
    unsourced_block_ids: tuple[UUID, ...]
    sensitive_excluded_block_ids: tuple[UUID, ...]

    @property
    def warnings(self) -> dict[ScopeWarning, int]:
        found = {
            ScopeWarning.UNSOURCED_BLOCKS: len(self.unsourced_block_ids),
            ScopeWarning.SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT: len(
                self.sensitive_excluded_block_ids
            ),
        }
        return {warning: count for warning, count in found.items() if count}


def _ids(values: Iterable[UUID]) -> list[str]:
    return sorted(str(value) for value in values)


def resolve_scope(
    items: Iterable[ScopeItem], pages: Iterable[ScopePage], blocks: Iterable[ScopeBlock]
) -> ScopeResolution:
    """The pages and blocks covered by `items`, in the order of `pages` and `blocks`.

    `pages` and `blocks` are the whole document, drafts included: that is how a named draft is told
    from an unknown page. An item that names something outside them is not this function's concern
    (the service refuses it before)."""
    page_list = list(pages)
    page_state: Mapping[UUID, str] = {page.id: page.state for page in page_list}
    block_list = list(blocks)
    by_id = {block.id: block for block in block_list}
    listed = tuple(items)

    included_pages = _targets(listed, ScopeItemType.PAGE, excluded=False)
    included_blocks = _targets(listed, ScopeItemType.BLOCK, excluded=False)
    excluded_pages = _targets(listed, ScopeItemType.PAGE, excluded=True)
    excluded_blocks = _targets(listed, ScopeItemType.BLOCK, excluded=True)

    # Same as the database for every named target, excluded or not.
    named_pages = included_pages | excluded_pages
    named_blocks = included_blocks | excluded_blocks
    not_archived = {p for p in named_pages if page_state.get(p) != _ARCHIVED}
    not_archived |= {
        b
        for b in named_blocks
        if (block := by_id.get(b)) is None or page_state.get(block.page_id) != _ARCHIVED
    }
    if not_archived:
        pages_refused = {p for p in not_archived if p in page_state}
        raise KimokoError(
            ErrorCode.SCOPE_NOT_ARCHIVED,
            extensions={
                "page_ids": _ids(pages_refused),
                "block_ids": _ids(not_archived - pages_refused),
            },
        )
    named_sensitive = {
        b for b in included_blocks if by_id[b].sensitivity in NEVER_PUBLISHED_SENSITIVITIES
    }
    if named_sensitive:
        raise KimokoError(
            ErrorCode.SACRED_NOT_PUBLISHABLE, extensions={"block_ids": _ids(named_sensitive)}
        )

    restricted = bool(included_pages or included_blocks)
    block_pages = {by_id[b].page_id for b in included_blocks}
    covered_pages = [
        page.id
        for page in page_list
        if page.state == _ARCHIVED
        and page.id not in excluded_pages
        and (not restricted or page.id in included_pages or page.id in block_pages)
    ]
    covered_set = set(covered_pages)
    covered = [
        block
        for block in block_list
        if block.page_id in covered_set
        and block.id not in excluded_blocks
        and (not restricted or block.page_id in included_pages or block.id in included_blocks)
    ]

    kept = [b for b in covered if b.sensitivity not in NEVER_PUBLISHED_SENSITIVITIES]
    left_out = [b for b in covered if b.sensitivity in NEVER_PUBLISHED_SENSITIVITIES]
    return ScopeResolution(
        page_ids=tuple(covered_pages),
        block_ids=tuple(b.id for b in kept),
        unsourced_block_ids=tuple(b.id for b in kept if b.unsourced),
        sensitive_excluded_block_ids=tuple(b.id for b in left_out),
    )


def _targets(items: Iterable[ScopeItem], item_type: ScopeItemType, *, excluded: bool) -> set[UUID]:
    """The pages (or the blocks) named by the items of that type, excluded or not."""
    found: set[UUID] = set()
    for item in items:
        if item.item_type is item_type and item.excluded is excluded:
            target = item.page_id if item_type is ScopeItemType.PAGE else item.block_id
            if target is not None:
                found.add(target)
    return found
