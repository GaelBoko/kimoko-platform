"""What the public copy of an archived page contains (E11.2b; R16, R18; INV-3, INV-8, INV-12;
H-18)."""

from __future__ import annotations

import json
from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.publication.domain.public_copy import (
    PUBLIC_POSITIONS_VERSION,
    TEXT_SEPARATOR,
    CopyBlock,
    CopyPage,
    public_identifier,
    select_page_copy,
    select_publication_copies,
)

P1, P2, P3 = (UUID(int=i) for i in (1, 2, 3))
B1, B2, B3, B4, B5 = (UUID(int=100 + i) for i in range(1, 6))
CANARY = "CANARI-E11-2B"

OCR_POSITIONS: dict[str, object] = {
    "version": 1,
    "engine": "tesseract:fra",
    "engine_version": "5.3.0/1",
    "unit": "pixel",
    "pages": [
        {
            "page": 1,
            "width": 100,
            "height": 200,
            "words": [{"t": "Mouyondzi", "b": [1, 2, 3, 4], "o": 0, "c": 91.5}],
        }
    ],
}
AUDIO_POSITIONS: dict[str, object] = {
    "version": 1,
    "engine": "faster-whisper-small",
    "engine_version": "1.0/1",
    "unit": "second",
    "language": "fr",
    "duration": 12.5,
    "words": [{"i": 0, "t": "bonjour", "s": 0.0, "e": 0.8, "p": 0.97, "o": 0}],
}


def _block(
    block_id: UUID,
    position: int,
    *,
    text: str | None = None,
    positions: dict[str, object] | None = None,
    sensitivity: str = "none",
    source_count: int = 1,
    block_type: str = "text",
) -> CopyBlock:
    return CopyBlock(
        id=block_id,
        position=position,
        block_type=block_type,
        sensitivity=sensitivity,
        source_count=source_count,
        text=text,
        positions=positions,
    )


def _page(
    *blocks: CopyBlock, page_id: UUID = P1, number: int = 7, state: str = "archived"
) -> CopyPage:
    return CopyPage(id=page_id, number=number, state=state, blocks=tuple(blocks))


# --- Selection ---------------------------------------------------------------------------------


def test_whole_page_keeps_every_block_in_position_order() -> None:
    page = _page(_block(B2, 2, text="deux"), _block(B1, 1, text="un"), number=12)
    copy = select_page_copy(page, {B1, B2})
    assert copy is not None
    assert copy.page_id == P1
    assert copy.number == 12
    assert copy.is_partial is False
    assert [b.id for b in copy.blocks] == [B1, B2]
    assert [b.position for b in copy.blocks] == [1, 2]
    assert copy.public_text == f"un{TEXT_SEPARATOR}deux"


def test_chosen_blocks_make_a_partial_page_and_other_pages_blocks_are_ignored() -> None:
    page = _page(_block(B1, 1, text="un"), _block(B2, 2, text="deux"), _block(B3, 3))
    copy = select_page_copy(page, {B2, B4, B5})  # B4, B5 belong to other pages
    assert copy is not None
    assert copy.is_partial is True
    assert [b.id for b in copy.blocks] == [B2]
    assert copy.public_text == "deux"


def test_no_kept_block_gives_no_copy() -> None:
    assert select_page_copy(_page(_block(B1, 1, text="un")), {B4}) is None
    assert select_page_copy(_page(), set()) is None


@pytest.mark.parametrize("state", ["draft", "withdrawn"])
def test_a_page_that_is_not_archived_is_refused(state: str) -> None:
    with pytest.raises(KimokoError) as caught:
        select_page_copy(_page(_block(B1, 1), state=state), {B1})
    assert caught.value.code is ErrorCode.SCOPE_NOT_ARCHIVED
    assert caught.value.extensions == {"page_ids": [str(P1)], "block_ids": []}


@pytest.mark.parametrize("sensitivity", ["sacred", "restricted"])
def test_a_kept_sensitive_block_refuses_the_whole_page(sensitivity: str) -> None:
    page = _page(
        _block(B3, 1, sensitivity=sensitivity),
        _block(B1, 2, text="un"),
        _block(B2, 3, sensitivity=sensitivity),
    )
    with pytest.raises(KimokoError) as caught:
        select_page_copy(page, {B1, B2, B3})
    assert caught.value.code is ErrorCode.SACRED_NOT_PUBLISHABLE
    assert caught.value.extensions == {"block_ids": sorted([str(B2), str(B3)])}


def test_a_sensitive_block_left_out_only_makes_the_page_partial() -> None:
    page = _page(_block(B1, 1, text="un"), _block(B2, 2, sensitivity="sacred"))
    copy = select_page_copy(page, {B1})
    assert copy is not None
    assert copy.is_partial is True
    assert [b.id for b in copy.blocks] == [B1]


def test_is_unsourced_is_a_block_without_any_source() -> None:
    page = _page(
        _block(B1, 1, source_count=0), _block(B2, 2, source_count=1), _block(B3, 3, source_count=3)
    )
    copy = select_page_copy(page, {B1, B2, B3})
    assert copy is not None
    assert [b.is_unsourced for b in copy.blocks] == [True, False, False]


def test_public_block_keeps_type_and_position() -> None:
    copy = select_page_copy(_page(_block(B1, 4, block_type="image")), {B1})
    assert copy is not None
    assert copy.blocks[0].block_type == "image"
    assert copy.blocks[0].position == 4


# --- Public text and positions -----------------------------------------------------------------


def test_blocks_without_text_are_skipped_in_the_public_text() -> None:
    page = _page(
        _block(B1, 1, text="un"),
        _block(B2, 2, text=None),
        _block(B3, 3, text=""),
        _block(B4, 4, text="quatre"),
    )
    copy = select_page_copy(page, {B1, B2, B3, B4})
    assert copy is not None
    assert copy.public_text == f"un{TEXT_SEPARATOR}quatre"
    assert len(copy.blocks) == 4


def test_no_positions_gives_none() -> None:
    copy = select_page_copy(_page(_block(B1, 1, text="un")), {B1})
    assert copy is not None
    assert copy.word_positions is None


def test_offsets_follow_the_public_text() -> None:
    page = _page(
        _block(B1, 1, text="Mouyondzi", positions=OCR_POSITIONS),
        _block(B2, 2, text="sans positions"),
        _block(B3, 3, text="bonjour", positions=AUDIO_POSITIONS),
    )
    copy = select_page_copy(page, {B1, B2, B3})
    assert copy is not None
    positions = copy.word_positions
    assert positions is not None
    assert positions["version"] == PUBLIC_POSITIONS_VERSION
    blocks = positions["blocks"]
    assert isinstance(blocks, list)
    assert [(b["position"], b["offset"]) for b in blocks] == [
        (1, 0),
        (3, len("Mouyondzi") + len("sans positions") + 2 * len(TEXT_SEPARATOR)),
    ]
    assert copy.public_text[blocks[1]["offset"] :].startswith("bonjour")


def test_positions_of_a_block_without_text_are_ignored() -> None:
    page = _page(_block(B1, 1, text=None, positions=OCR_POSITIONS), _block(B2, 2, text="deux"))
    copy = select_page_copy(page, {B1, B2})
    assert copy is not None
    assert copy.word_positions is None
    assert copy.public_text == "deux"


def test_ocr_positions_keep_only_the_allowed_keys() -> None:
    copy = select_page_copy(_page(_block(B1, 1, text="Mouyondzi", positions=OCR_POSITIONS)), {B1})
    assert copy is not None
    assert copy.word_positions is not None
    assert copy.word_positions["blocks"] == [
        {
            "position": 1,
            "offset": 0,
            "unit": "pixel",
            "pages": [
                {
                    "page": 1,
                    "width": 100,
                    "height": 200,
                    "words": [{"t": "Mouyondzi", "o": 0, "b": [1, 2, 3, 4]}],
                }
            ],
        }
    ]


def test_audio_positions_keep_only_the_allowed_keys() -> None:
    copy = select_page_copy(_page(_block(B1, 1, text="bonjour", positions=AUDIO_POSITIONS)), {B1})
    assert copy is not None
    assert copy.word_positions is not None
    assert copy.word_positions["blocks"] == [
        {
            "position": 1,
            "offset": 0,
            "unit": "second",
            "words": [{"t": "bonjour", "o": 0, "s": 0.0, "e": 0.8}],
        }
    ]


@pytest.mark.parametrize(
    "positions",
    [
        {"unit": "metre", "words": []},
        {"unit": "pixel"},
        {"unit": "pixel", "pages": [{"page": 1, "width": 1, "height": 1, "words": [{"o": 0}]}]},
        {
            "unit": "pixel",
            "pages": [
                {"page": 1, "width": 1, "height": 1, "words": [{"t": "a", "o": 0, "b": [1, 2, 3]}]}
            ],
        },
        {"unit": "second", "words": [{"t": "a", "o": True}]},
        {"unit": "second", "words": [{"t": "a", "o": 0, "s": "zéro"}]},
        {"unit": "second", "words": ["a"]},
        {"unit": "pixel", "pages": [{"page": 1, "width": "1", "height": 1, "words": []}]},
    ],
)
def test_an_unknown_positions_shape_is_refused(positions: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r"word|unit|positions"):
        select_page_copy(_page(_block(B1, 1, text="a", positions=positions)), {B1})


# --- Public identifier -------------------------------------------------------------------------


def test_public_identifier() -> None:
    assert public_identifier("mouyondzi", "carnets-1952", 12) == "mouyondzi/carnets-1952/p/12"
    assert public_identifier("a" * 64, "b" * 96, 1) == f"{'a' * 64}/{'b' * 96}/p/1"


@pytest.mark.parametrize(
    ("org_slug", "doc_slug"),
    [
        ("a", "carnets"),
        ("Mouyondzi", "carnets"),
        ("a" * 65, "carnets"),
        ("mou/yondzi", "carnets"),
        ("mouyondzi", "c"),
        ("mouyondzi", "Carnets"),
        ("mouyondzi", "c" * 97),
        ("mouyondzi", "car/nets"),
    ],
)
def test_public_identifier_refuses_a_slug_out_of_rule(org_slug: str, doc_slug: str) -> None:
    with pytest.raises(ValueError, match="slug"):
        public_identifier(org_slug, doc_slug, 1)


@pytest.mark.parametrize("number", [0, -3, True])
def test_public_identifier_refuses_a_number_out_of_rule(number: int) -> None:
    with pytest.raises(ValueError, match="page number"):
        public_identifier("mouyondzi", "carnets", number)


# --- Several pages -----------------------------------------------------------------------------


def test_publication_copies_follow_page_ids_and_skip_empty_pages() -> None:
    pages = [
        _page(_block(B1, 1, text="un"), page_id=P1, number=1),
        _page(_block(B2, 1, text="deux"), page_id=P2, number=2),
        _page(_block(B3, 1, text="trois"), page_id=P3, number=3),
    ]
    copies = select_publication_copies(pages, [P3, P2, P1], [B1, B3])
    assert [c.page_id for c in copies] == [P3, P1]
    assert [c.number for c in copies] == [3, 1]


# --- Properties --------------------------------------------------------------------------------

_SAFE_TEXT = st.text(alphabet="abcdefghij ", max_size=12)


@st.composite
def _pages(draw: st.DrawFn) -> tuple[CopyPage, set[UUID]]:
    count = draw(st.integers(min_value=0, max_value=8))
    positions = draw(st.permutations(range(1, count + 1)))
    blocks: list[CopyBlock] = []
    published: set[UUID] = set()
    for index, position in enumerate(positions):
        block_id = UUID(int=1000 + index)
        is_published = draw(st.booleans())
        text = draw(st.one_of(st.none(), _SAFE_TEXT))
        with_positions = draw(st.booleans())
        if is_published:
            published.add(block_id)
            words = [{"t": text or "", "o": 0, "s": 0.0, "e": 1.0}]
        else:
            text = f"{text or ''}{CANARY}"
            words = [{"t": CANARY, "o": 0, "s": 0.0, "e": 1.0}]
        blocks.append(
            _block(
                block_id,
                position,
                text=text,
                positions={"unit": "second", "words": words} if with_positions else None,
                sensitivity=draw(st.sampled_from(["none", "personal"])),
                source_count=draw(st.integers(min_value=0, max_value=3)),
            )
        )
    return _page(*blocks), published


@given(_pages())
def test_property_the_copy_never_holds_what_is_not_published(
    case: tuple[CopyPage, set[UUID]],
) -> None:
    page, published = case
    copy = select_page_copy(page, published)
    if not published:
        assert copy is None
        return
    assert copy is not None
    assert {b.id for b in copy.blocks} == published
    assert CANARY not in copy.public_text
    assert CANARY not in json.dumps(copy.word_positions)
    sources = {b.id: b.source_count for b in page.blocks}
    for block in copy.blocks:
        assert block.is_unsourced == (sources[block.id] == 0)
    assert copy.is_partial == (len(published) < len(page.blocks))
    positions = [b.position for b in copy.blocks]
    assert positions == sorted(positions)


@given(_pages())
def test_property_each_offset_points_to_the_block_text(case: tuple[CopyPage, set[UUID]]) -> None:
    page, published = case
    copy = select_page_copy(page, published)
    if copy is None or copy.word_positions is None:
        return
    texts = {b.position: b.text for b in page.blocks}
    blocks = copy.word_positions["blocks"]
    assert isinstance(blocks, list)
    for entry in blocks:
        text = texts[entry["position"]]
        assert text
        offset = entry["offset"]
        assert copy.public_text[offset : offset + len(text)] == text


@given(_pages(), st.sampled_from(["sacred", "restricted"]), st.integers(min_value=0, max_value=9))
def test_property_a_published_sensitive_block_always_refuses(
    case: tuple[CopyPage, set[UUID]], sensitivity: str, position: int
) -> None:
    page, published = case
    sensitive = _block(UUID(int=9999), 100 + position, text="x", sensitivity=sensitivity)
    with pytest.raises(KimokoError) as caught:
        select_page_copy(_page(*page.blocks, sensitive), published | {sensitive.id})
    assert caught.value.code is ErrorCode.SACRED_NOT_PUBLISHABLE
