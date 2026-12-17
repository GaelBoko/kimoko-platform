"""What runs in an extraction process of the pool (E6.1b, ADR 0040).

Kept apart from the provider so that a freshly spawned process imports as little as possible. The
PDF comes from the parent as bytes; nothing is read from the host and nothing is written.
"""

from __future__ import annotations

from io import BytesIO

from kimoko.modules.ingestion.domain.pdf_text import ExtractedPdf, PdfTextError

__all__ = ["extract"]


def extract(pdf: bytes, max_chars: int) -> ExtractedPdf:
    import pypdf
    from pypdf.errors import PyPdfError

    try:
        reader = pypdf.PdfReader(BytesIO(pdf), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfTextError("encrypted")
        pages: list[str] = []
        total = 0
        for page in reader.pages:
            try:
                found = page.extract_text() or ""
            except (PyPdfError, ValueError, KeyError, TypeError, RecursionError):
                found = ""  # a broken page does not hide the readable ones
            pages.append(found)
            total += len(found)
            if total > max_chars:  # more than can be kept: no need to read the rest
                break
    except PdfTextError:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, RecursionError, OSError):
        raise PdfTextError("unreadable") from None
    return ExtractedPdf(pypdf.__version__, tuple(pages))
