"""The macro gate of office files and the events of an import (E7.2c; ADR 0049). Pure, plus the
process function on in-memory files."""

from __future__ import annotations

import zipfile
from io import BytesIO
from uuid import UUID

import pytest

from kimoko.core.events import DomainEvent, event_class
from kimoko.modules.archiving import events as archiving_events
from kimoko.modules.ingestion.domain.conversion import ConversionError
from kimoko.modules.ingestion.domain.macros import (
    has_macro_part,
    has_script_binding,
    ole_has_macro_entry,
)
from kimoko.modules.ingestion.events import ImportConversionFailed, ImportConverted
from kimoko.modules.ingestion.providers import _conversion_worker

OLE_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")


def _zip(parts: dict[str, bytes]) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _entry(name: str) -> bytes:
    """A 128-byte directory entry of a compound file for `name`."""
    raw = name.encode("utf-16-le") + b"\x00\x00"
    return raw.ljust(64, b"\x00") + len(raw).to_bytes(2, "little") + b"\x00" * 62


def _ole(*names: str, text: bytes = b"") -> bytes:
    header = OLE_MAGIC + b"\x00" * (512 - len(OLE_MAGIC))
    return header + b"".join(_entry(n) for n in names) + text


# --- Where macros live ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "names",
    [
        ["word/vbaProject.bin"],
        ["xl/vbaProject.bin", "xl/workbook.xml"],
        ["ppt/VBAPROJECT.BIN"],
        ["xl/macrosheets/sheet1.xml"],
        ["Basic/Standard/Module1.xml"],
        ["Scripts/python/x.py"],
        ["basic/script-lc.xml"],
        ["\\Basic\\x.xml"],
    ],
)
def test_a_macro_store_is_recognised(names: list[str]):
    assert has_macro_part(names) is True


@pytest.mark.parametrize(
    "names",
    [
        ["word/document.xml", "word/media/image1.png", "[Content_Types].xml"],
        ["content.xml", "styles.xml", "META-INF/manifest.xml", "Pictures/a.png"],
        ["word/basics.xml", "xl/scripts.xml"],  # a name that merely starts alike, not a directory
    ],
)
def test_an_ordinary_office_file_has_no_macro_store(names: list[str]):
    assert has_macro_part(names) is False


def test_a_script_event_binding_is_found_even_across_two_pieces():
    marker = b"script:event-listener"
    assert has_script_binding(b"<office:scripts>" + marker + b' script:event-name="dom:load"')
    assert not has_script_binding(b"<text:p>Page 1</text:p>")


@pytest.mark.parametrize("name", ["_VBA_PROJECT", "_VBA_PROJECT_CUR", "VBA", "Macros"])
def test_a_compound_file_with_a_macro_entry_is_recognised(name: str):
    assert ole_has_macro_entry(_ole("Root Entry", "WordDocument", name)) is True


def test_a_compound_file_without_a_macro_entry_passes():
    assert ole_has_macro_entry(_ole("Root Entry", "WordDocument", "1Table")) is False


def test_text_that_only_says_macros_is_not_a_macro_entry():
    text = "Macros".encode("utf-16-le") + b"\x00\x00"
    padded = b"x" + text  # not on a directory slot: just text
    assert ole_has_macro_entry(_ole("Root Entry", text=padded)) is False
    # On a slot but with a name length that disagrees: not an entry either.
    wrong = text.ljust(64, b"\x00") + (2).to_bytes(2, "little") + b"\x00" * 62
    assert ole_has_macro_entry(OLE_MAGIC + b"\x00" * 504 + wrong) is False


def test_something_that_is_not_a_compound_file_has_no_ole_macro_entry():
    assert ole_has_macro_entry(b"PK\x03\x04" + _entry("Macros")) is False


# --- The gate, on whole files ---------------------------------------------------------------


def _code(data: bytes) -> str:
    with pytest.raises(ConversionError) as error:
        _conversion_worker.check_no_macros(data)
    return error.value.code


def test_an_ooxml_file_with_a_vba_project_is_refused():
    assert _code(_zip({"word/document.xml": b"<w/>", "word/vbaProject.bin": b"x"})) == (
        "macros_present"
    )


def test_an_odf_file_with_a_basic_library_is_refused():
    assert _code(_zip({"content.xml": b"<c/>", "Basic/Standard/Module1.xml": b"x"})) == (
        "macros_present"
    )


def test_an_odf_file_with_an_event_bound_to_a_script_is_refused():
    content = (
        b'<office:scripts><script:event-listener script:event-name="dom:load"/></office:scripts>'
    )
    assert _code(_zip({"content.xml": b"<a>" * 5 + content})) == "macros_present"


def test_a_legacy_file_with_a_vba_project_is_refused():
    assert _code(_ole("Root Entry", "WordDocument", "_VBA_PROJECT")) == "macros_present"


def test_clean_office_files_pass():
    _conversion_worker.check_no_macros(
        _zip({"word/document.xml": b"<w/>", "[Content_Types].xml": b"x"})
    )
    _conversion_worker.check_no_macros(_zip({"content.xml": b"<text:p>Page</text:p>"}))
    _conversion_worker.check_no_macros(_ole("Root Entry", "WordDocument"))


@pytest.mark.parametrize("data", [b"", b"just text", b"%PDF-1.7", b"PK\x03\x04broken"])
def test_what_is_not_an_office_file_is_unreadable_not_clean(data: bytes):
    assert _code(data) == "unreadable"


# --- Events ---------------------------------------------------------------------------------


def test_the_events_of_a_conversion_go_through_the_outbox_payload_and_back():
    one, two, three = (UUID(int=n) for n in (1, 2, 3))
    event = ImportConverted(
        imported_file_id=one,
        page_count=2,
        conversion_engine="libreoffice-7.4.7.2 + pypdf-7.3.1",
        rendition_file_id=two,
        page_rendition_file_ids=(two, three),
        page_preview_file_ids=(three, one),
    )
    assert ImportConverted.from_payload(event.payload()) == event
    failed = ImportConversionFailed(imported_file_id=one, error_code="macros_present")
    assert ImportConversionFailed.from_payload(failed.payload()) == failed
    assert event.aggregate_id == one


def test_archiving_finds_the_events_by_name():
    names = {"ImportConverted", "ImportConversionFailed"}
    assert {event_class(name).__name__ for name in names} == names
    uploaded: type[DomainEvent] = event_class("ImportUploaded")
    assert uploaded is archiving_events.ImportUploaded
    assert uploaded.aggregate_field == "imported_file_id"
