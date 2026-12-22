"""What is read in the bytes of a file for `security.formats` and `hidden_metadata.strip`
(E10.3c2, ADR 0063). Counts and kinds only (DB-17)."""

from __future__ import annotations

from collections.abc import Callable
from io import BytesIO

from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    NameObject,
)

from kimoko.modules.publication.domain.inspection import inspect

SECRET = "canarie10"


def _pdf(build: Callable[[PdfWriter], None] | None = None) -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    if build is not None:
        build(writer)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _image(fmt: str, exif: bool = False, **save: object) -> bytes:
    image = Image.new("RGB", (8, 8), "white")
    out = BytesIO()
    if exif:
        data = Image.Exif()
        data[315] = SECRET  # Artist
        data[271] = "Acme"  # Make
        data[0x8825] = {1: "S"}  # GPS IFD
        save["exif"] = data
    image.save(out, fmt, **save)  # type: ignore[arg-type]
    return out.getvalue()


def test_a_clean_pdf_has_nothing_to_report():
    found = inspect(_pdf())
    assert found.media_type == "application/pdf"
    assert found.readable
    assert found.inspectable
    assert found.active_content == ()
    assert found.hidden_metadata == {}


def test_javascript_open_action_and_attachments_in_a_pdf_are_found():
    def build(w: PdfWriter) -> None:
        w.add_attachment("a.txt", b"secret")
        names = w._root_object["/Names"]
        names[NameObject("/JavaScript")] = DictionaryObject()
        w._root_object[NameObject("/OpenAction")] = DictionaryObject(
            {NameObject("/S"): NameObject("/JavaScript")}
        )

    found = inspect(_pdf(build))
    assert found.active_content == ("javascript", "open_action")
    assert found.hidden_metadata == {"attachments": 1}


def test_a_launch_action_of_a_link_and_a_comment_are_found():
    def build(w: PdfWriter) -> None:
        action = DictionaryObject({NameObject("/S"): NameObject("/Launch")})
        link = DictionaryObject(
            {NameObject("/Subtype"): NameObject("/Link"), NameObject("/A"): action}
        )
        note = DictionaryObject({NameObject("/Subtype"): NameObject("/Text")})
        w.pages[0][NameObject("/Annots")] = ArrayObject([w._add_object(link), w._add_object(note)])

    found = inspect(_pdf(build))
    assert found.active_content == ("launch",)
    assert found.hidden_metadata == {"annotations": 1}  # a link alone is not a comment


def test_the_author_of_a_pdf_is_reported_but_the_producer_is_not():
    def build(w: PdfWriter) -> None:
        w.add_metadata({"/Author": SECRET, "/Producer": "WeasyPrint", "/Title": "T"})

    found = inspect(_pdf(build))
    assert found.hidden_metadata == {"properties": 1}
    assert SECRET not in repr(found)


def test_a_pdf_that_cannot_be_parsed_is_unreadable_not_clean():
    found = inspect(b"%PDF-1.7\nthis is not a pdf")
    assert found.media_type == "application/pdf"
    assert found.readable is False


def test_an_encrypted_pdf_is_unreadable():
    def build(w: PdfWriter) -> None:
        w.encrypt("pw")

    assert inspect(_pdf(build)).readable is False


def test_exif_of_a_jpeg_names_the_author_the_device_and_the_place():
    found = inspect(_image("JPEG", exif=True))
    assert found.media_type == "image/jpeg"
    assert set(found.hidden_metadata) >= {"exif", "gps", "author", "device"}
    assert SECRET not in repr(found)


def test_an_image_without_metadata_is_clean():
    assert inspect(_image("PNG")).hidden_metadata == {}
    assert inspect(_image("JPEG")).hidden_metadata == {}


def test_a_comment_of_a_png_is_reported():
    out = BytesIO()
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_text("Comment", SECRET)
    Image.new("RGB", (4, 4)).save(out, "PNG", pnginfo=info)
    assert inspect(out.getvalue()).hidden_metadata == {"text_chunks": 1}


def test_a_type_that_is_not_a_pdf_or_an_image_is_not_inspectable():
    found = inspect(b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 40)
    assert found.inspectable is False


def test_an_unreadable_image_is_reported_as_such():
    found = inspect(_image("PNG")[:40])  # cut short, the header still says PNG
    assert found.media_type == "image/png"
    assert found.readable is False
