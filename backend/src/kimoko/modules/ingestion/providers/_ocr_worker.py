"""What runs in a preparation process of the pool (E6.1c, ADR 0041).

Decoding an image or rendering a PDF is parsing untrusted input with native libraries: it runs in a
process of its own, which the parent kills if it overruns. It receives bytes and returns PNG pages;
nothing is read from the host and nothing is written. Tesseract itself runs in another process,
started by the parent.
"""

from __future__ import annotations

from io import BytesIO

from kimoko.modules.ingestion.domain.ocr import OcrError

__all__ = ["prepare_image", "render_pdf"]

RENDER_DPI = 300  # what Tesseract reads best; lowered for a page too large for `max_pixels`
_PDF_POINTS_PER_INCH = 72


def _png(image: object) -> bytes:
    from PIL import Image

    assert isinstance(image, Image.Image)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def prepare_image(data: bytes, max_pixels: int) -> bytes:
    """The first frame of an image as a grey PNG, upright; `OcrError` if it cannot be read or has
    more than `max_pixels` (checked on the header, before anything is decoded)."""
    from PIL import Image, ImageOps

    try:
        with Image.open(BytesIO(data)) as image:
            width, height = image.size
            if width < 1 or height < 1 or width * height > max_pixels:
                raise OcrError("too_large")
            image.seek(0)
            upright = ImageOps.exif_transpose(image)
            return _png(upright.convert("L"))
    except OcrError:
        raise
    except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError):
        raise OcrError("unreadable") from None


def render_pdf(pdf: bytes, max_pages: int, max_pixels: int) -> tuple[list[bytes], int]:
    """The first `max_pages` pages as grey PNG, and the number of pages of the PDF."""
    import pypdfium2
    from pypdfium2 import PdfiumError

    try:
        document = pypdfium2.PdfDocument(pdf)
    except (PdfiumError, ValueError, RuntimeError):
        raise OcrError("unreadable") from None  # damaged, or protected by a password
    try:
        count = len(document)
        pages: list[bytes] = []
        for index in range(min(count, max_pages)):
            page = document[index]
            try:
                width, height = page.get_size()
                if width <= 0 or height <= 0:
                    continue
                scale = RENDER_DPI / _PDF_POINTS_PER_INCH
                if width * height * scale * scale > max_pixels:
                    scale = (max_pixels / (width * height)) ** 0.5
                bitmap = page.render(scale=scale, grayscale=True)
                pages.append(_png(bitmap.to_pil()))
            except (PdfiumError, ValueError, RuntimeError, OSError):
                continue  # a broken page does not hide the readable ones
            finally:
                page.close()
        return pages, count
    finally:
        document.close()
