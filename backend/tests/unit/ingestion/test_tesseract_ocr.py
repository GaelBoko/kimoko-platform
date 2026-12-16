"""Preparation of images and PDF for the OCR, and the process boundary (E6.1c; ADR 0041).

The real Tesseract is read in `@pytest.mark.slow`, and only where it is installed (the image of
`worker-ingest` has it).
"""

from __future__ import annotations

import shutil
import sys
from io import BytesIO

import pytest
from PIL import Image, ImageDraw, ImageFont

from kimoko.modules.ingestion.domain.ocr import OcrError
from kimoko.modules.ingestion.providers import _ocr_worker
from kimoko.modules.ingestion.providers.tesseract_ocr import TesseractOcr
from tests.fixtures.pdfs import blank_pdf, encrypted_pdf


def _png(width: int, height: int, mode: str = "RGB") -> bytes:
    buffer = BytesIO()
    Image.new(mode, (width, height), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def test_an_image_becomes_a_grey_png():
    prepared = _ocr_worker.prepare_image(_png(40, 20), 10_000)
    with Image.open(BytesIO(prepared)) as image:
        assert (image.format, image.mode, image.size) == ("PNG", "L", (40, 20))


def test_an_image_over_the_pixel_limit_is_refused_before_it_is_decoded():
    with pytest.raises(OcrError) as error:
        _ocr_worker.prepare_image(_png(200, 100), 10_000)
    assert error.value.code == "too_large"


@pytest.mark.parametrize("data", [b"", b"not an image", b"\x89PNG\r\n\x1a\n" + b"x" * 40])
def test_what_is_not_an_image_is_unreadable(data: bytes):
    with pytest.raises(OcrError) as error:
        _ocr_worker.prepare_image(data, 10_000)
    assert error.value.code == "unreadable"


def test_the_pages_of_a_pdf_are_rendered_up_to_the_limit_and_all_are_counted():
    pages, count = _ocr_worker.render_pdf(blank_pdf(3), 2, 50_000_000)
    assert (len(pages), count) == (2, 3)
    with Image.open(BytesIO(pages[0])) as image:
        assert image.mode == "L"
        assert abs(image.size[0] - 2480) <= 1  # A4 at 300 dpi
        assert abs(image.size[1] - 3508) <= 1


def test_a_page_too_large_for_the_limit_is_rendered_smaller():
    (page,), count = _ocr_worker.render_pdf(blank_pdf(1), 1, 100_000)
    assert count == 1
    with Image.open(BytesIO(page)) as image:
        assert image.size[0] * image.size[1] <= 105_000  # up to a pixel of rounding


@pytest.mark.parametrize("pdf", [b"%PDF-1.7 not really a pdf " * 20, encrypted_pdf("x", "secret")])
def test_a_damaged_or_protected_pdf_is_unreadable(pdf: bytes):
    with pytest.raises(OcrError) as error:
        _ocr_worker.render_pdf(pdf, 5, 50_000_000)
    assert error.value.code == "unreadable"


async def test_a_missing_tesseract_is_a_defect_of_the_image_not_of_the_document():
    with pytest.raises(RuntimeError, match="not installed"):
        await TesseractOcr(binary="kimoko-no-such-binary").version()


async def test_a_program_that_is_not_tesseract_is_refused():
    with pytest.raises(RuntimeError, match="not usable"):
        await TesseractOcr(binary=sys.executable).version()


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
async def test_the_real_tesseract_reads_french_and_positions_the_words():
    font = ImageFont.load_default(size=48)
    image = Image.new("L", (1400, 200), "white")
    ImageDraw.Draw(image).text((40, 60), "Le marché de Brazzaville", fill="black", font=font)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    engine = TesseractOcr()
    try:
        assert (await engine.version())[0].isdigit()
        outcome = await engine.recognize_image(buffer.getvalue(), max_pixels=50_000_000)
    finally:
        engine.close()
    (page,) = outcome.pages
    words = [w for paragraph in page.paragraphs for line in paragraph for w in line]
    assert "Brazzaville" in " ".join(w.text for w in words)
    assert all(0 <= w.left < w.right <= page.width for w in words)
