"""The extraction process of the text layer (E6.1b; ADR 0040): a real pool, real PDFs written by
hand. A PDF that cannot be read is an error of its own, never a crash of the worker."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from kimoko.modules.ingestion.domain.pdf_text import PdfTextError, recognized
from kimoko.modules.ingestion.providers.pypdf_extractor import PypdfExtractor
from tests.fixtures.pdfs import blank_pdf, encrypted_pdf, text_pdf


@pytest.fixture
async def extractor() -> AsyncIterator[PypdfExtractor]:
    pool = PypdfExtractor(workers=1, timeout_seconds=60)
    yield pool
    pool.close()


async def test_the_text_of_each_page_is_read_with_its_accents(extractor: PypdfExtractor):
    extracted = await extractor.extract(
        text_pdf("Le marché de Brazzaville", "Étude n° 2"), max_chars=10_000
    )
    assert extracted.library_version == extractor.library_version
    found = recognized(extracted.pages)
    assert found is not None
    assert "marché de Brazzaville" in found.text
    assert "Étude" in found.text


async def test_a_pdf_without_a_text_layer_gives_no_text(extractor: PypdfExtractor):
    extracted = await extractor.extract(blank_pdf(2), max_chars=10_000)
    assert recognized(extracted.pages) is None


async def test_reading_stops_once_enough_text_is_found(extractor: PypdfExtractor):
    extracted = await extractor.extract(text_pdf(*["mot " * 20] * 10), max_chars=100)
    assert 1 < len(extracted.pages) < 10


async def test_a_pdf_that_asks_for_a_password_is_refused_as_such(extractor: PypdfExtractor):
    with pytest.raises(PdfTextError) as raised:
        await extractor.extract(encrypted_pdf("Secret", "mot-de-passe-fictif"), max_chars=10_000)
    assert raised.value.code == "encrypted"


@pytest.mark.parametrize("garbage", [b"", b"not a pdf at all", b"%PDF-1.7 " + b"\x00" * 300])
async def test_damaged_bytes_are_unreadable_and_the_pool_survives(
    extractor: PypdfExtractor, garbage: bytes
):
    with pytest.raises(PdfTextError) as raised:
        await extractor.extract(garbage, max_chars=10_000)
    assert raised.value.code == "unreadable"
    again = await extractor.extract(text_pdf("Encore"), max_chars=10_000)
    assert recognized(again.pages) is not None


async def test_an_extraction_that_overruns_is_killed_not_awaited():
    pool = PypdfExtractor(workers=1, timeout_seconds=0.001)
    try:
        with pytest.raises(PdfTextError) as raised:
            await pool.extract(text_pdf("Lent"), max_chars=10_000)  # a spawn takes longer
        assert raised.value.code == "timeout"
    finally:
        pool.close()
