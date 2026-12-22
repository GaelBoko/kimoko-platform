"""Resolution of the scope of a publication request (E10.2a; API-14; INV-3, INV-12)."""

from __future__ import annotations

from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.publication.domain.scope import (
    NEVER_PUBLISHED_SENSITIVITIES,
    ScopeBlock,
    ScopeItem,
    ScopeItemType,
    ScopePage,
    ScopeWarning,
    resolve_scope,
)

P1, P2, P3, P4 = (UUID(int=i) for i in (1, 2, 3, 4))
B1, B2, B3, B4, B5 = (UUID(int=100 + i) for i in range(1, 6))

PAGES = [
    ScopePage(P1, "archived"),
    ScopePage(P2, "archived"),
    ScopePage(P3, "draft"),
    ScopePage(P4, "withdrawn"),
]
BLOCKS = [
    ScopeBlock(B1, P1, "none", unsourced=False),
    ScopeBlock(B2, P1, "none", unsourced=True),
    ScopeBlock(B3, P2, "sacred", unsourced=False),
    ScopeBlock(B4, P2, "restricted", unsourced=True),
    ScopeBlock(B5, P3, "none", unsourced=False),
]
DOCUMENT = ScopeItem(ScopeItemType.DOCUMENT)


def page(page_id: UUID, *, excluded: bool = False) -> ScopeItem:
    return ScopeItem(ScopeItemType.PAGE, page_id=page_id, excluded=excluded)


def block(block_id: UUID, *, excluded: bool = False) -> ScopeItem:
    return ScopeItem(ScopeItemType.BLOCK, block_id=block_id, excluded=excluded)


def test_a_document_covers_every_archived_page_and_skips_drafts_and_withdrawn():
    result = resolve_scope([DOCUMENT], PAGES, BLOCKS)
    assert result.page_ids == (P1, P2)
    assert result.block_ids == (B1, B2)


def test_sacred_and_restricted_blocks_are_left_out_and_counted():
    result = resolve_scope([DOCUMENT], PAGES, BLOCKS)
    assert result.sensitive_excluded_block_ids == (B3, B4)
    assert result.warnings[ScopeWarning.SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT] == 2


def test_unsourced_kept_blocks_are_counted_but_a_left_out_one_is_not():
    result = resolve_scope([DOCUMENT], PAGES, BLOCKS)
    assert result.unsourced_block_ids == (B2,)  # B4 is unsourced but left out
    assert result.warnings[ScopeWarning.UNSOURCED_BLOCKS] == 1


def test_no_warning_when_there_is_nothing_to_say():
    result = resolve_scope([DOCUMENT, page(P1, excluded=True)], PAGES[:1], BLOCKS[:1])
    assert result.warnings == {}


def test_a_page_item_restricts_the_scope_to_that_page():
    result = resolve_scope([DOCUMENT, page(P1)], PAGES, BLOCKS)
    assert result.page_ids == (P1,)
    assert result.block_ids == (B1, B2)


def test_a_block_item_brings_the_block_alone_and_its_page_is_listed():
    result = resolve_scope([DOCUMENT, block(B2)], PAGES, BLOCKS)
    assert result.page_ids == (P1,)
    assert result.block_ids == (B2,)


def test_an_exclusion_removes_a_page_or_a_block():
    assert resolve_scope([DOCUMENT, page(P2, excluded=True)], PAGES, BLOCKS).page_ids == (P1,)
    result = resolve_scope([DOCUMENT, block(B1, excluded=True)], PAGES, BLOCKS)
    assert result.block_ids == (B2,)
    assert result.page_ids == (P1, P2)


def test_an_excluded_block_of_an_included_page_is_removed():
    result = resolve_scope([DOCUMENT, page(P1), block(B1, excluded=True)], PAGES, BLOCKS)
    assert result.block_ids == (B2,)


def test_excluding_a_draft_is_refused_like_naming_it():
    with pytest.raises(KimokoError) as refused:
        resolve_scope([DOCUMENT, page(P3, excluded=True)], PAGES, BLOCKS)
    assert refused.value.code is ErrorCode.SCOPE_NOT_ARCHIVED


@pytest.mark.parametrize("target", [P3, P4])
def test_a_page_that_is_not_archived_is_refused_with_its_identifier(target: UUID):
    with pytest.raises(KimokoError) as refused:
        resolve_scope([DOCUMENT, page(target)], PAGES, BLOCKS)
    assert refused.value.code is ErrorCode.SCOPE_NOT_ARCHIVED
    assert refused.value.extensions == {"page_ids": [str(target)], "block_ids": []}


def test_a_block_of_a_draft_page_is_refused_with_its_identifier():
    with pytest.raises(KimokoError) as refused:
        resolve_scope([DOCUMENT, page(P3), block(B5)], PAGES, BLOCKS)
    assert refused.value.code is ErrorCode.SCOPE_NOT_ARCHIVED
    assert refused.value.extensions == {"page_ids": [str(P3)], "block_ids": [str(B5)]}


def test_naming_a_sacred_or_restricted_block_is_refused():
    for target in (B3, B4):
        with pytest.raises(KimokoError) as refused:
            resolve_scope([DOCUMENT, block(target)], PAGES, BLOCKS)
        assert refused.value.code is ErrorCode.SACRED_NOT_PUBLISHABLE
        assert refused.value.extensions == {"block_ids": [str(target)]}


def test_naming_the_page_of_a_sacred_block_is_not_naming_the_block():
    result = resolve_scope([DOCUMENT, page(P2)], PAGES, BLOCKS)
    assert result.block_ids == ()
    assert result.page_ids == (P2,)
    assert result.sensitive_excluded_block_ids == (B3, B4)


def test_excluding_a_sacred_block_that_is_named_is_the_way_back():
    result = resolve_scope([DOCUMENT, page(P2), block(B3, excluded=True)], PAGES, BLOCKS)
    assert result.sensitive_excluded_block_ids == (B4,)


SENSITIVITIES = st.sampled_from(
    ["none", "personal_data", "identifiable_person", "community_knowledge", "restricted", "sacred"]
)
STATES = st.sampled_from(["draft", "archived", "withdrawn"])


@st.composite
def documents(draw: st.DrawFn) -> tuple[list[ScopePage], list[ScopeBlock], list[ScopeItem]]:
    pages = [ScopePage(UUID(int=i), draw(STATES)) for i in range(1, draw(st.integers(1, 5)) + 1)]
    blocks = [
        ScopeBlock(
            UUID(int=1000 + i),
            draw(st.sampled_from(pages)).id,
            draw(SENSITIVITIES),
            draw(st.booleans()),
        )
        for i in range(draw(st.integers(0, 8)))
    ]
    items = [DOCUMENT]
    for _ in range(draw(st.integers(0, 4))):
        excluded = draw(st.booleans())
        if blocks and draw(st.booleans()):
            items.append(block(draw(st.sampled_from(blocks)).id, excluded=excluded))
        else:
            items.append(page(draw(st.sampled_from(pages)).id, excluded=excluded))
    return pages, blocks, items


@given(documents())
def test_a_resolution_never_holds_a_draft_a_withdrawn_page_or_a_sensitive_block(
    drawn: tuple[list[ScopePage], list[ScopeBlock], list[ScopeItem]],
):
    pages, blocks, items = drawn
    try:
        result = resolve_scope(items, pages, blocks)
    except KimokoError as refused:
        refusal = refused.code
    else:
        refusal = None
    if refusal is not None:
        assert refusal in {ErrorCode.SCOPE_NOT_ARCHIVED, ErrorCode.SACRED_NOT_PUBLISHABLE}
        return
    state = {p.id: p.state for p in pages}
    sensitivity = {b.id: b.sensitivity for b in blocks}
    owner = {b.id: b.page_id for b in blocks}
    assert all(state[p] == "archived" for p in result.page_ids)
    assert all(sensitivity[b] not in NEVER_PUBLISHED_SENSITIVITIES for b in result.block_ids)
    assert all(owner[b] in result.page_ids for b in result.block_ids)
    assert not set(result.block_ids) & set(result.sensitive_excluded_block_ids)
    excluded = {i.page_id for i in items if i.excluded and i.page_id}
    excluded_blocks = {i.block_id for i in items if i.excluded and i.block_id}
    assert not excluded & set(result.page_ids)
    assert not excluded_blocks & set(result.block_ids)
