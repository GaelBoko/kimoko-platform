"""The pure side of the OCR (E6.1c; ADR 0041): hOCR to words, text, quality and positions."""

from __future__ import annotations

import json

from kimoko.modules.ingestion.domain import ocr
from kimoko.modules.ingestion.domain.ocr import OcrPage, OcrWord, parse_hocr, recognized

HOCR = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" lang="fr">
 <head><meta name='ocr-system' content='tesseract 5.3.0' /></head>
 <body>
  <div class='ocr_page' id='page_1' title='image "x"; bbox 0 0 1000 800; ppageno 0'>
   <div class='ocr_carea' id='block_1_1' title="bbox 10 10 500 100">
    <p class='ocr_par' id='par_1_1' lang='fra' title="bbox 10 10 500 100">
     <span class='ocr_line' id='line_1_1' title="bbox 10 10 500 50">
      <span class='ocrx_word' id='word_1_1' title='bbox 10 10 90 50; x_wconf 96'>Le</span>
      <span class='ocrx_word' id='word_1_2' title='bbox 100 10 300 50; x_wconf 90'>marché</span>
     </span>
     <span class='ocr_line' id='line_1_2' title="bbox 10 60 500 100">
      <span class='ocrx_word' id='word_1_3' title='bbox 10 60 200 100; x_wconf 80'>
       <strong>de</strong> <em>Brazza</em></span>
     </span>
    </p>
    <p class='ocr_par' id='par_1_2' lang='fra' title="bbox 10 120 500 160">
     <span class='ocr_line' id='line_1_3' title="bbox 10 120 500 160">
      <span class='ocrx_word' id='word_1_4' title='bbox 10 120 200 160; x_wconf 70'>
       Fin &amp; suite</span>
      <span class='ocrx_word' id='word_1_5' title='bbox 210 120 260 160; x_wconf -1'>  </span>
     </span>
    </p>
   </div>
  </div>
 </body>
</html>"""


def test_hocr_gives_the_paragraphs_lines_and_words_with_their_boxes():
    (page,) = parse_hocr(HOCR)
    assert (page.width, page.height) == (1000, 800)
    assert len(page.paragraphs) == 2
    first, second = page.paragraphs
    assert [[w.text for w in line] for line in first] == [["Le", "marché"], ["de Brazza"]]
    assert [[w.text for w in line] for line in second] == [["Fin & suite"]]  # a blank word is gone
    assert first[0][1].confidence == 90.0
    assert (first[0][1].left, first[0][1].top, first[0][1].right, first[0][1].bottom) == (
        100,
        10,
        300,
        50,
    )


def test_several_pages_make_several_ocr_pages():
    two = HOCR.replace("</body>", HOCR[HOCR.index("<div class='ocr_page'") : HOCR.index("</body>")])
    pages = parse_hocr(two)
    assert len(pages) == 2


def test_an_empty_or_foreign_document_has_no_page():
    assert parse_hocr("") == ()
    assert parse_hocr("<html><body><p>hello</p></body></html>") == ()


def _page(*lines: str) -> OcrPage:
    words = tuple(
        tuple(
            OcrWord(w, i * 10, n * 10, i * 10 + 9, n * 10 + 9, 80.0)
            for i, w in enumerate(line.split())
        )
        for n, line in enumerate(lines)
    )
    return OcrPage(100, 100, (words,))


def test_the_text_separates_words_lines_paragraphs_and_pages():
    first = _page("un deux", "trois")
    second = OcrPage(100, 100, (_page("quatre").paragraphs[0], _page("cinq").paragraphs[0]))
    result = recognized([first, second], "5.3.0")
    assert result is not None
    assert result.text == "un deux\ntrois\n\nquatre\n\ncinq"
    assert not result.truncated


def test_the_quality_is_the_mean_confidence_between_zero_and_one():
    word = lambda c: OcrWord("x", 0, 0, 1, 1, c)  # noqa: E731
    page = OcrPage(10, 10, (((word(100.0), word(50.0), word(None)),),))
    result = recognized([page], "5.3.0")
    assert result is not None
    assert result.quality == 0.75  # an unknown confidence is not counted
    unknown = recognized([OcrPage(10, 10, (((word(None),),),))], "5.3.0")
    assert unknown is not None
    assert unknown.quality is None


def test_the_positions_point_into_the_text_and_carry_the_engine():
    result = recognized([_page("un deux", "trois")], "5.3.0")
    assert result is not None
    document = json.loads(result.positions)
    assert document["version"] == 1
    assert document["engine"] == ocr.ENGINE
    assert document["engine_version"] == "5.3.0/1"
    (page,) = document["pages"]
    assert (page["page"], page["width"], page["height"]) == (1, 100, 100)
    for word in page["words"]:
        start = word["o"]
        assert result.text[start : start + len(word["t"])] == word["t"]
    assert [w["t"] for w in page["words"]] == ["un", "deux", "trois"]


def test_a_text_over_the_limit_is_cut_and_the_positions_stop_with_it():
    result = recognized([_page("alpha beta gamma delta")], "5.3.0", limit=12)
    assert result is not None
    assert result.truncated
    assert result.text == "alpha beta"
    words = json.loads(result.positions)["pages"][0]["words"]
    assert [w["t"] for w in words] == ["alpha", "beta"]


def test_no_word_gives_nothing():
    assert recognized([], "5.3.0") is None
    assert recognized([OcrPage(10, 10)], "5.3.0") is None


def test_a_new_version_of_the_engine_is_a_new_run():
    assert ocr.engine_version("5.3.0") != ocr.engine_version("5.4.0")
