"""What runs in a process of the pool for the derivatives (E6.3a, ADR 0043).

Decoding an image or rendering a PDF is parsing untrusted input with native libraries: it runs in a
process of its own, which the parent kills if it overruns. It receives bytes and returns WebP
images; nothing is read from the host and nothing is written. The WebP is encoded from the pixels
only: no EXIF, no GPS, no colour profile of the original goes through.
"""

from __future__ import annotations

from io import BytesIO

from kimoko.modules.ingestion.domain.derivatives import (
    LIGHT_EDGE,
    THUMBNAIL_EDGE,
    DerivativeError,
    DerivativeKind,
    fit,
    wants_light_copy,
)

__all__ = ["image_derivatives", "pdf_thumbnail"]

_QUALITY = {DerivativeKind.THUMBNAIL: 75, DerivativeKind.LIGHT_COPY: 80}
_Made = tuple[str, bytes, int, int]  # kind, WebP, width, height


def _webp(image: object, kind: DerivativeKind, edge: int) -> _Made:
    from PIL import Image

    assert isinstance(image, Image.Image)
    size = fit(image.width, image.height, edge)
    reduced = image if size == image.size else image.resize(size, Image.Resampling.LANCZOS)
    buffer = BytesIO()
    reduced.save(buffer, format="WEBP", quality=_QUALITY[kind], method=4)  # no `exif`, no `icc`
    return kind.value, buffer.getvalue(), reduced.width, reduced.height


def image_derivatives(data: bytes, max_pixels: int, always_light: bool = False) -> list[_Made]:
    """The thumbnail, and the light copy if the image is large (or `always_light`, for the public
    copy, E11.2c1: never enlarged), of the first frame of an image; `DerivativeError` if it cannot
    be read or has more than `max_pixels` (checked on the header)."""
    from PIL import Image, ImageOps

    try:
        with Image.open(BytesIO(data)) as image:
            width, height = image.size
            if width < 1 or height < 1 or width * height > max_pixels:
                raise DerivativeError("too_large")
            image.seek(0)
            upright = ImageOps.exif_transpose(image)
            has_alpha = upright.mode in ("RGBA", "LA", "PA") or "transparency" in upright.info
            pixels = upright.convert("RGBA" if has_alpha else "RGB")
            made = [_webp(pixels, DerivativeKind.THUMBNAIL, THUMBNAIL_EDGE)]
            if always_light or wants_light_copy(pixels.width, pixels.height):
                made.append(_webp(pixels, DerivativeKind.LIGHT_COPY, LIGHT_EDGE))
            return made
    except DerivativeError:
        raise
    except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError):
        raise DerivativeError("unreadable") from None


def pdf_thumbnail(data: bytes, max_pixels: int) -> list[_Made]:
    """The thumbnail of the first page of a PDF."""
    import pypdfium2
    from pypdfium2 import PdfiumError

    try:
        document = pypdfium2.PdfDocument(data)
    except (PdfiumError, ValueError, RuntimeError):
        raise DerivativeError("unreadable") from None  # damaged, or protected by a password
    try:
        if len(document) < 1:
            raise DerivativeError("unreadable")
        page = document[0]
        try:
            width, height = page.get_size()
            if width <= 0 or height <= 0 or width * height > max_pixels:
                raise DerivativeError("too_large")
            scale = THUMBNAIL_EDGE / max(width, height)
            bitmap = page.render(scale=scale)
            return [_webp(bitmap.to_pil().convert("RGB"), DerivativeKind.THUMBNAIL, THUMBNAIL_EDGE)]
        except (PdfiumError, ValueError, RuntimeError, OSError):
            raise DerivativeError("unreadable") from None
        finally:
            page.close()
    finally:
        document.close()
