"""What runs in a process of the pool for the public copy (E11.2c1, ADR 0069).

Parsing a PDF is parsing untrusted input with a library: it runs in a process of its own, which the
parent kills if it overruns (the scheme of ADR 0040 and 0043). It receives bytes and returns bytes;
nothing is read from the host and nothing is written.

`clean_pdf` rebuilds the PDF from its pages only. What the document catalog carries does not come
along: properties (`/Info` other than the producer pypdf sets), XMP, attachments (`/EmbeddedFiles`,
`/AF`), named JavaScript, `/OpenAction`, `/AA`, forms. On each page, the keys that can hide a value
(`/Metadata`, `/PieceInfo`, `/AA`, `/AF`) are removed, and so are the annotations, except a link
to an address or within the document. The result is no longer a PDF/A-3 (ADR 0067).
"""

from __future__ import annotations

from io import BytesIO
from typing import Any, Final, cast

__all__ = ["CopyWorkerError", "clean_pdf"]

MAX_PAGES: Final = 500
_PAGE_KEYS: Final = ("/Metadata", "/PieceInfo", "/AA", "/AF")
_SAFE_ACTIONS: Final = frozenset({"/URI", "/GoTo"})


class CopyWorkerError(Exception):
    """`unreadable` (damaged, encrypted, empty) or `too_large` (more than `MAX_PAGES` pages)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _kept_annotation(annotation: object) -> bool:
    found = cast(Any, annotation).get_object()
    if str(found.get("/Subtype", "")) != "/Link" or "/AA" in found:
        return False
    if "/A" not in found:
        return True
    return str(found["/A"].get_object().get("/S", "")) in _SAFE_ACTIONS


def clean_pdf(data: bytes) -> tuple[bytes, int]:
    """The cleaned PDF and its number of pages."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import PyPdfError
    from pypdf.generic import ArrayObject, NameObject

    try:
        reader = PdfReader(BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise CopyWorkerError("unreadable")
        count = len(reader.pages)
        if count < 1:
            raise CopyWorkerError("unreadable")
        if count > MAX_PAGES:
            raise CopyWorkerError("too_large")
        writer = PdfWriter()
        for source in reader.pages:
            page = writer.add_page(source)
            for key in _PAGE_KEYS:
                if key in page:
                    del page[NameObject(key)]
            annotations = cast(Any, page.get("/Annots"))
            if annotations is not None:
                kept = [a for a in annotations.get_object() if _kept_annotation(a)]
                if kept:
                    page[NameObject("/Annots")] = ArrayObject(kept)
                else:
                    del page[NameObject("/Annots")]
        # A removed object is still written unless dropped: unreferenced, the inspection would not
        # see it, but its bytes would go public.
        writer.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
        out = BytesIO()
        writer.write(out)
        return out.getvalue(), count
    except CopyWorkerError:
        raise
    except (PyPdfError, OSError, ValueError, KeyError, TypeError, AttributeError):
        raise CopyWorkerError("unreadable") from None
