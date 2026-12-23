"""`clean_pdf`, called directly, without the pool (E11.2c1, ADR 0069)."""

from __future__ import annotations

from io import BytesIO
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter

from kimoko.modules.publication.domain.inspection import inspect
from kimoko.modules.publication.providers import _copy_worker
from kimoko.modules.publication.providers._copy_worker import CopyWorkerError, clean_pdf
from tests.fixtures.dirty_files import CANARY, dirty_pdf, plain_pdf


def _annotations(pdf: bytes) -> list[Any]:
    page = PdfReader(BytesIO(pdf)).pages[0]
    return [a.get_object() for a in page.get("/Annots", []) or []]


def test_the_dirty_pdf_is_dirty_before() -> None:
    found = inspect(dirty_pdf())
    assert found.active_content
    assert found.hidden_metadata


def test_a_cleaned_pdf_has_no_active_content_nor_hidden_metadata() -> None:
    cleaned, pages = clean_pdf(dirty_pdf())
    found = inspect(cleaned)
    assert (found.media_type, found.readable) == ("application/pdf", True)
    assert found.active_content == ()
    assert dict(found.hidden_metadata) == {}
    assert pages == 1


def test_no_canary_survives_the_cleaning() -> None:
    cleaned, _ = clean_pdf(dirty_pdf())
    assert CANARY.encode() not in cleaned


def test_the_pages_are_kept() -> None:
    cleaned, pages = clean_pdf(dirty_pdf(pages=3))
    assert pages == 3
    assert len(PdfReader(BytesIO(cleaned)).pages) == 3


def test_a_link_to_an_address_is_kept_and_the_other_annotations_go() -> None:
    kept = _annotations(clean_pdf(dirty_pdf())[0])
    assert len(kept) == 1
    (link,) = kept
    assert str(link["/Subtype"]) == "/Link"
    assert str(link["/A"]["/S"]) == "/URI"


def test_page_metadata_and_page_actions_are_removed() -> None:
    page = PdfReader(BytesIO(clean_pdf(dirty_pdf())[0])).pages[0]
    for key in ("/Metadata", "/AA", "/PieceInfo", "/AF"):
        assert key not in page


def test_the_catalog_carries_no_attachment_action_nor_form() -> None:
    reader = PdfReader(BytesIO(clean_pdf(dirty_pdf())[0]))
    root: Any = reader.trailer["/Root"]
    for key in ("/OpenAction", "/AA", "/AcroForm", "/Names", "/Metadata", "/AF"):
        assert key not in root
    info: Any = reader.metadata or {}
    assert not any(key in info for key in ("/Author", "/Keywords", "/Subject"))


def test_a_page_without_annotations_stays_without() -> None:
    cleaned, _ = clean_pdf(plain_pdf())
    assert _annotations(cleaned) == []


def test_an_encrypted_pdf_is_unreadable() -> None:
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.encrypt("mot-de-passe-fictif")
    out = BytesIO()
    writer.write(out)
    with pytest.raises(CopyWorkerError) as caught:
        clean_pdf(out.getvalue())
    assert caught.value.code == "unreadable"


@pytest.mark.parametrize("data", [b"not a pdf at all", b"", b"%PDF-1.7\n%%EOF"])
def test_bytes_that_are_not_a_pdf_are_unreadable(data: bytes) -> None:
    with pytest.raises(CopyWorkerError) as caught:
        clean_pdf(data)
    assert caught.value.code == "unreadable"


def test_more_pages_than_the_limit_is_too_large(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_copy_worker, "MAX_PAGES", 2)
    with pytest.raises(CopyWorkerError) as caught:
        clean_pdf(plain_pdf(pages=3))
    assert caught.value.code == "too_large"
    assert clean_pdf(plain_pdf(pages=2))[1] == 2
