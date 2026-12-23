from __future__ import annotations

from dataclasses import asdict
from datetime import date

import pytest

from kimoko.modules.archiving.domain import richtext_html
from kimoko.modules.archiving.domain.page_html import build_html, date_label
from kimoko.modules.archiving.domain.rendition import (
    PageLabels,
    RenditionBlock,
    RenditionError,
    RenditionFile,
    RenditionPage,
)
from kimoko.modules.archiving.services.labels import page_labels

LABELS = PageLabels(
    undated="Non datée",
    pdf_attached="Fichier PDF joint",
    audio_file="Fichier audio",
    sha256="Empreinte",
    media_type="Type",
    size="Taille",
)
SHA = "a" * 64


def text_block(text: str = "Bonjour", position: int = 1) -> RenditionBlock:
    document = {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}],
    }
    return RenditionBlock(position, "text", "fr", text_content=document)


def page(**changes: object) -> RenditionPage:
    values: dict[str, object] = {
        "title": "Le marché de 1958",
        "language": "fr",
        "date_start": date(1958, 3, 12),
        "date_end": None,
        "date_precision": "day",
        "author_label": "Collecte communautaire",
        "section_label": None,
        "blocks": (text_block(),),
    }
    values.update(changes)
    return RenditionPage(**values)  # type: ignore[arg-type]


def test_the_page_shows_its_title_date_and_author() -> None:
    html = build_html(page(), LABELS)
    assert "<h1>Le marché de 1958</h1>" in html
    assert "12 mars 1958 · Collecte communautaire" in html
    assert "<p>Bonjour</p>" in html


def test_no_brand_and_no_number_is_printed() -> None:
    html = build_html(page(), LABELS).lower()
    assert "kimoko" not in html
    assert "archiv" not in html  # neither the number nor the date of archiving, ADR 0029


@pytest.mark.parametrize(
    ("precision", "start", "end", "expected"),
    [
        ("day", date(1958, 3, 12), None, "12 mars 1958"),
        ("month", date(1958, 3, 1), None, "mars 1958"),
        ("year", date(1958, 1, 1), None, "1958"),
        ("year", date(1958, 1, 1), date(1960, 12, 31), "1958 2013 1960"),
        ("decade", date(1950, 1, 1), date(1959, 12, 31), "195020131959"),
        ("undated", None, None, "Non datée"),
    ],
)
def test_the_date_keeps_the_precision_the_author_chose(
    precision: str, start: date | None, end: date | None, expected: str
) -> None:
    label = date_label(page(date_precision=precision, date_start=start, date_end=end), LABELS)
    assert label == expected


def test_everything_dynamic_is_escaped() -> None:
    attack = "<script>alert(1)</script>\"'"
    html = build_html(page(title=attack, author_label=attack, blocks=(text_block(attack),)), LABELS)
    assert "<script>" not in html
    assert html.count("&lt;script&gt;") >= 3


def test_a_language_tag_cannot_break_out_of_its_attribute() -> None:
    block = RenditionBlock(1, "text", 'fr" onload="x', text_content=text_block().text_content)
    html = build_html(page(blocks=(block,)), LABELS)
    assert "onload" not in html
    assert '<div class="block" lang="fr">' in html


def test_an_image_is_a_resource_of_memory_never_an_address() -> None:
    image = RenditionBlock(
        1, "image", "fr", caption='Une "photo"', file=RenditionFile("image/png", SHA, 3, b"png")
    )
    html = build_html(page(blocks=(image,)), LABELS)
    assert 'src="kimoko-block:1"' in html
    assert "http" not in html
    assert "<figcaption>Une &quot;photo&quot;</figcaption>" in html


def test_a_pdf_and_an_audio_are_described_by_their_fingerprint() -> None:
    pdf = RenditionBlock(1, "pdf", "fr", file=RenditionFile("application/pdf", SHA, 10, b"%PDF"))
    audio = RenditionBlock(
        2, "audio", "fr", caption="Entretien", file=RenditionFile("audio/flac", "b" * 64, 20, b"f")
    )
    html = build_html(page(blocks=(pdf, audio)), LABELS)
    assert "Fichier PDF joint" in html
    assert SHA in html
    assert "b" * 64 in html
    assert "Entretien" in html


def test_a_link_is_printed_with_its_address() -> None:
    document = {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {
                        "type": "text",
                        "text": "voir",
                        "marks": [
                            {"type": "bold"},
                            {"type": "link", "attrs": {"href": "https://x.org/?a=1&b=2"}},
                        ],
                    }
                ],
            }
        ],
    }
    html = richtext_html.to_html(document)
    assert "<strong>voir</strong>" in html
    assert "(https://x.org/?a=1&amp;b=2)" in html
    assert "<a " not in html


def test_the_whole_closed_schema_renders() -> None:
    def para(*content: object) -> dict[str, object]:
        return {"type": "paragraph", "content": list(content)}

    document = {
        "type": "doc",
        "content": [
            {"type": "heading", "attrs": {"level": 2}, "content": [{"type": "text", "text": "T"}]},
            {"type": "blockquote", "content": [para({"type": "text", "text": "q"})]},
            {
                "type": "orderedList",
                "attrs": {"start": 3, "type": "a"},
                "content": [{"type": "listItem", "content": [para({"type": "text", "text": "x"})]}],
            },
            {"type": "bulletList", "content": [{"type": "listItem", "content": [para()]}]},
            {"type": "codeBlock", "content": [{"type": "text", "text": "a < b"}]},
            {"type": "horizontalRule"},
            para(
                {"type": "text", "text": "a"},
                {"type": "hardBreak"},
                {
                    "type": "text",
                    "text": "b",
                    "marks": [
                        {"type": "code"},
                        {"type": "strike"},
                        {"type": "underline"},
                        {"type": "italic"},
                    ],
                },
            ),
        ],
    }
    html = richtext_html.to_html(document)
    for fragment in (
        "<h2>T</h2>",
        '<ol start="3" type="a">',
        "<pre>a &lt; b</pre>",
        "<hr>",
        "<br>",
    ):
        assert fragment in html


@pytest.mark.parametrize(
    "document",
    [
        {"type": "paragraph"},
        {"type": "doc", "content": [{"type": "script"}]},
        {"type": "doc", "content": [{"type": "heading", "attrs": {"level": 9}}]},
        {"type": "doc", "content": [{"type": "text", "text": "x", "marks": [{"type": "color"}]}]},
        {"type": "doc", "content": "text"},
    ],
)
def test_what_is_outside_the_schema_is_refused_not_dropped(document: dict[str, object]) -> None:
    with pytest.raises(RenditionError) as raised:
        richtext_html.to_html(document)
    assert raised.value.code == "richtext_invalid"


def test_a_page_without_block_or_with_a_file_block_without_file_is_refused() -> None:
    with pytest.raises(RenditionError):
        build_html(page(blocks=()), LABELS)
    with pytest.raises(RenditionError) as raised:
        build_html(page(blocks=(RenditionBlock(1, "pdf", "fr"),)), LABELS)
    assert raised.value.code == "block_file_missing"


@pytest.mark.parametrize("locale", ["fr", "en"])
def test_every_label_is_in_both_catalogues(locale: str) -> None:
    labels = page_labels(locale)
    assert all(value and not value.startswith("archiving.") for value in asdict(labels).values())


def test_an_archived_page_renders_as_before_without_any_trace_of_an_excerpt() -> None:
    """E11.2c2 (ADR 0070): the archiving never sets `excerpt`; a sealed page renders unchanged."""
    plain = build_html(page(), LABELS)
    assert plain == build_html(page(excerpt=None), LABELS)
    assert plain == build_html(page(excerpt=""), LABELS)
    assert "<strong>" not in plain
    marked = build_html(page(excerpt="MENTION"), LABELS)
    assert marked.replace('<p class="meta"><strong>MENTION</strong></p>', "", 1) == plain


def test_the_excerpt_is_printed_once_escaped_under_the_meta_line() -> None:
    html = build_html(page(excerpt="<b>&</b>"), LABELS)
    mention = '<p class="meta"><strong>&lt;b&gt;&amp;&lt;/b&gt;</strong></p>'
    assert html.count(mention) == 1
    assert "<b>&</b>" not in html
    meta = html.index('<p class="meta">12 mars 1958')
    assert meta < html.index(mention) < html.index("<p>Bonjour</p>")
