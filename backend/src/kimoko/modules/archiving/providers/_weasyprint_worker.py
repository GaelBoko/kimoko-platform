"""What runs in a render process of the pool (ARCHITECTURE.md §6, ADR 0029).

Kept apart from the renderer so that a freshly spawned process imports as little as possible. The
process has no network and no file of the host to read: the only resources it resolves are the
images and attachments the parent hands over, and any other address is refused (SECURITY_MODEL.md).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from io import BytesIO
from typing import Any, Final

from kimoko.modules.archiving.domain.rendition import RenditionError

__all__ = ["MAX_IMAGE_PIXELS", "render"]

# About 200 MB once decoded as RGBA; a 600 dpi A4 scan is 35 million pixels.
MAX_IMAGE_PIXELS: Final = 50_000_000
_PASS_THROUGH: Final = {
    "JPEG": ("image/jpeg", frozenset({"RGB", "L"})),
    "PNG": ("image/png", frozenset({"RGB", "RGBA", "L", "LA", "P"})),
}


def normalize_image(content: bytes) -> tuple[bytes, str]:
    """An image PDF/A can embed: JPEG and PNG as they are, anything else (TIFF, WebP, GIF, CMYK,
    16 bits) as PNG. The original file is sealed separately, unchanged (ADR 0029)."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(BytesIO(content)) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise RenditionError("image_too_large")
            image.load()
            known = _PASS_THROUGH.get(image.format or "")
            if known is not None and image.mode in known[1]:
                return content, known[0]
            upright = ImageOps.exif_transpose(image)
            has_alpha = upright.mode in {"RGBA", "LA", "PA"} or "transparency" in upright.info
            converted = upright.convert("RGBA" if has_alpha else "RGB")
            out = BytesIO()
            converted.save(out, "PNG")
            return out.getvalue(), "image/png"
    except RenditionError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise RenditionError("image_unreadable") from None


def render(
    html: str,
    images: Mapping[str, tuple[bytes, str]],
    attachments: Sequence[tuple[str, str, bytes]],
) -> tuple[bytes, int]:
    """PDF/A-3b of `html` and its number of pages.

    `images` maps `kimoko-block:<n>` to (content, declared type);
    `attachments` are (name, description, content) of the PDF blocks."""
    from weasyprint import HTML, Attachment
    from weasyprint.urls import URLFetcher, URLFetcherResponse

    ready = {url: normalize_image(content) for url, (content, _) in images.items()}

    class MemoryOnly(URLFetcher):  # type: ignore[misc]
        """No network, no file of the host: only what the parent handed over."""

        def __init__(self) -> None:
            super().__init__(allowed_protocols=())

        def fetch(self, url: str, headers: Any = None) -> Any:  # noqa: ANN401 - untyped base class
            if url in ready:
                body, media_type = ready[url]
                return URLFetcherResponse(url, body, {"Content-Type": media_type})
            raise ValueError("resource refused")

    fetcher = MemoryOnly()
    try:
        files = [
            Attachment(
                string=content,
                name=name,
                description=description,
                relationship="Source",
                url_fetcher=fetcher,
            )
            for name, description, content in attachments
        ]
        document = HTML(string=html, url_fetcher=fetcher).render()
        page_count = len(document.pages)
        pdf = document.write_pdf(pdf_variant="pdf/a-3b", attachments=files)
    except RenditionError:
        raise
    except Exception:  # the render process boundary: nothing but a stable code leaves it
        raise RenditionError("render_failed") from None
    if pdf is None:  # pragma: no cover - write_pdf returns bytes without a target
        raise RenditionError("render_failed")
    return bytes(pdf), page_count
