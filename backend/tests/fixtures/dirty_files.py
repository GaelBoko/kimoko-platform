"""Fictitious files that carry what a public copy must not (E11.2c1): properties, attachment,
JavaScript, annotations, EXIF. Every value is invented."""

from __future__ import annotations

from io import BytesIO

from PIL import Image
from pypdf import PdfWriter
from pypdf.annotations import FreeText, Link
from pypdf.generic import (
    DictionaryObject,
    NameObject,
    StreamObject,
    TextStringObject,
)

CANARY = "canari-e11-2c1"


def _bytes(writer: PdfWriter) -> bytes:
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _javascript() -> DictionaryObject:
    return DictionaryObject(
        {
            NameObject("/S"): NameObject("/JavaScript"),
            NameObject("/JS"): TextStringObject("app.alert(1);"),
        }
    )


def plain_pdf(pages: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(200, 200)
    return _bytes(writer)


def dirty_pdf(pages: int = 1) -> bytes:
    """Author, keywords, an attachment, an `/OpenAction` in JavaScript, a FreeText note, a link to
    an address, a link that runs JavaScript, and `/Metadata` and `/AA` on the first page."""
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(200, 200)
    writer.add_metadata({"/Author": f"Jeanne Fictive {CANARY}", "/Keywords": CANARY})
    writer.add_attachment("bloc.pdf", b"%PDF-1.4 " + CANARY.encode())
    writer._root_object[NameObject("/OpenAction")] = _javascript()
    writer.add_annotation(0, FreeText(text=CANARY, rect=(10, 10, 100, 50)))
    writer.add_annotation(0, Link(rect=(10, 60, 100, 80), url="https://example.org/source"))
    js_link = Link(rect=(10, 90, 100, 110), target_page_index=0)
    js_link[NameObject("/A")] = _javascript()
    writer.add_annotation(0, js_link)
    first = writer.pages[0]
    metadata = StreamObject()
    metadata.set_data(CANARY.encode())
    first[NameObject("/Metadata")] = writer._add_object(metadata)
    first[NameObject("/AA")] = DictionaryObject({NameObject("/O"): _javascript()})
    return _bytes(writer)


def exif_jpeg(width: int = 800, height: int = 600) -> bytes:
    image = Image.new("RGB", (width, height), "red")
    exif = image.getexif()
    exif[315] = f"Jeanne Fictive {CANARY}"  # Artist
    exif[271] = "Appareil fictif"  # Make
    out = BytesIO()
    image.save(out, "JPEG", exif=exif)
    return out.getvalue()


def plain_webp(width: int = 40, height: int = 30) -> bytes:
    out = BytesIO()
    Image.new("RGB", (width, height), "blue").save(out, "WEBP")
    return out.getvalue()
