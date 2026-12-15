"""Thumbnails and light copies of the images and PDF of a page (E6.3a; H-20, ADR 0043).

Pure: the sizes, the rules of what is made for what, and the contract of an engine. A derivative
is a recomputable copy, never part of the seal: the original stays what is read as proof.

- an `image` block gets a thumbnail (320 px on its longest side) and, if it is larger than that, a
  light copy (1600 px); neither is ever larger than the original;
- a `pdf` block gets the thumbnail of its first page (no compressed PDF: ADR 0043);
- an `audio` block gets a light copy in Opus at 48 kbps, only if it is lighter than the original
  (E6.3b, ADR 0044);
- a derivative carries no metadata of the original (EXIF, GPS, colour profile): it is re-encoded.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol

__all__ = [
    "AUDIO_BITRATE",
    "ENGINE_AUDIO",
    "ENGINE_IMAGE",
    "ENGINE_PDF",
    "LIGHT_EDGE",
    "MAX_PIXELS",
    "MEDIA_TYPE",
    "MEDIA_TYPE_AUDIO",
    "THUMBNAIL_EDGE",
    "AudioReducer",
    "Derivative",
    "DerivativeError",
    "DerivativeKind",
    "DerivativeMaker",
    "engine_version",
    "fit",
    "keeps_light_audio",
    "wants_light_copy",
]

ENGINE_IMAGE: Final = "pillow"
ENGINE_PDF: Final = "pypdfium2"
ENGINE_AUDIO: Final = "ffmpeg-libopus"
REVISION: Final = (
    "1"  # of our parameters (sizes, quality); the version of the library comes with it
)
THUMBNAIL_EDGE: Final = 320  # px, longest side
LIGHT_EDGE: Final = 1600
MAX_PIXELS: Final = 50_000_000  # of an image or of a rendered page (same limit as the OCR)
MEDIA_TYPE: Final = "image/webp"
MEDIA_TYPE_AUDIO: Final = "audio/ogg"  # Opus in an Ogg container
AUDIO_BITRATE: Final = 48_000  # bit/s


class DerivativeKind(StrEnum):
    THUMBNAIL = "thumbnail"
    LIGHT_COPY = "light_copy"


class DerivativeError(Exception):
    """An image or PDF that cannot be reduced: `too_large`, `unreadable`, `timeout`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class Derivative:
    kind: DerivativeKind
    data: bytes
    width: int | None  # None for an audio file
    height: int | None
    media_type: str = MEDIA_TYPE
    extension: str = "webp"


class DerivativeMaker(Protocol):
    async def library_versions(self) -> tuple[str, str]:
        """`(Pillow, pypdfium2)` versions: they identify a run. Raises `RuntimeError` if a library
        cannot be used (a defect of the image, not of the document)."""
        ...

    async def from_image(self, image: bytes, *, max_pixels: int) -> tuple[Derivative, ...]:
        """Raises `DerivativeError`."""
        ...

    async def from_pdf(self, pdf: bytes, *, max_pixels: int) -> tuple[Derivative, ...]:
        """The thumbnail of the first page. Raises `DerivativeError`."""
        ...


class AudioReducer(Protocol):
    async def version(self) -> str:
        """The version of the encoder: it identifies a run. Raises `RuntimeError` if `ffmpeg` or
        its Opus encoder cannot be used (a defect of the image, not of the recording)."""
        ...

    async def from_audio(self, audio: bytes) -> Derivative:
        """The light copy (kind `light_copy`, Opus). Raises `DerivativeError`."""
        ...


def engine_version(library_version: str) -> str:
    """The version of a run: a new library or new parameters are a new run."""
    return f"{library_version}/{REVISION}"


def fit(width: int, height: int, edge: int) -> tuple[int, int]:
    """The size of an image of `width` x `height` reduced to `edge` px on its longest side; an image
    already smaller is not enlarged."""
    longest = max(width, height)
    if longest <= edge:
        return width, height
    scale = edge / longest
    return max(1, round(width * scale)), max(1, round(height * scale))


def wants_light_copy(width: int, height: int) -> bool:
    """A light copy only exists if it is lighter: the image is larger than the light size."""
    return max(width, height) > LIGHT_EDGE


def keeps_light_audio(original_size: int, light_size: int) -> bool:
    """A light copy only exists if it is lighter than the original."""
    return 0 < light_size < original_size
