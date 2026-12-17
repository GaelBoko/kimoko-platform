"""Conversion of an imported file into pages: plan, limits, ZIP rules, errors (E7.2b; ADR 0048).

Pure. A file to import is converted into pages: office documents go through LibreOffice to a PDF,
a PDF is split one page at a time, an image is one page, a ZIP of images is one page per image
in natural order. Nothing here reads a file: the providers do, in processes of their own.

- limits are organisation settings (H-38): pages per import, time per file;
- the ZIP limits are fixed by SECURITY_MODEL §12.3 (SEC-09), not by settings;
- an error carries a stable code and never a name, a path or a text of the document.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol

from kimoko.modules.ingestion.domain.uploads import UploadPurpose, allowed_media_types

__all__ = [
    "DEFAULT_MAX_PAGES",
    "DEFAULT_TIMEOUT_SECONDS",
    "ZIP_MAX_ENTRIES",
    "ZIP_MAX_RATIO",
    "ZIP_MAX_UNCOMPRESSED",
    "ConversionError",
    "ConversionKind",
    "ConversionLimits",
    "ImageFile",
    "ImageImporter",
    "OfficeConverter",
    "PdfSplitter",
    "ZipEntry",
    "check_zip_entries",
    "natural_key",
    "office_extension",
    "plan_for",
]

DEFAULT_MAX_PAGES: Final = 1_000  # H-38
DEFAULT_TIMEOUT_SECONDS: Final = 300.0  # H-38
_MAX_PAGES_CEILING: Final = 10_000  # a setting cannot lift the limit above what the review handles
_MAX_TIMEOUT_CEILING: Final = 3_600.0

ZIP_MAX_ENTRIES: Final = 1_000  # SEC-09
ZIP_MAX_UNCOMPRESSED: Final = 2 * 1024**3
ZIP_MAX_RATIO: Final = 100

_OFFICE_EXTENSIONS: Final[dict[str, str]] = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.oasis.opendocument.text": "odt",
    "application/vnd.oasis.opendocument.spreadsheet": "ods",
    "application/vnd.oasis.opendocument.presentation": "odp",
    "application/msword": "doc",
    "application/vnd.ms-excel": "xls",
    "application/vnd.ms-powerpoint": "ppt",
}
_IMAGE_EXTENSIONS: Final = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"})
_ARCHIVE_EXTENSIONS: Final = frozenset(
    {".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".jar", ".docx", ".xlsx", ".pptx"}
)
_SYMLINK_MODE: Final = 0o120000
_DIGITS: Final = re.compile(r"(\d+)")


class ConversionKind(StrEnum):
    OFFICE = "office"
    PDF = "pdf"
    IMAGE = "image"
    ZIP_IMAGES = "zip_images"


class ConversionError(Exception):
    """A file that cannot be converted. `code` is stable and says nothing of the content:
    `unsupported`, `encrypted`, `unreadable`, `timeout`, `too_many_pages`, `too_large`,
    `multipage_tiff`, `conversion_failed`, `zip_too_many_entries`, `zip_too_large`,
    `zip_ratio`, `zip_nested`, `zip_unsafe_path`, `zip_symlink`, `zip_unsupported_entry`,
    `zip_empty`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _bounded_int(value: object, ceiling: int, default: int) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= ceiling:
        return value
    return default


def _bounded_seconds(value: object, ceiling: float, default: float) -> float:
    if isinstance(value, int | float) and not isinstance(value, bool) and 0 < value <= ceiling:
        return float(value)
    return default


@dataclass(frozen=True, slots=True)
class ConversionLimits:
    """H-38: what an organisation allows an import to cost."""

    max_pages: int = DEFAULT_MAX_PAGES
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS

    @classmethod
    def from_settings(cls, settings: Mapping[str, object]) -> ConversionLimits:
        """Reads `settings["import"]`; a missing, malformed or out-of-range value keeps the
        default."""
        section = settings.get("import")
        values: Mapping[str, object] = section if isinstance(section, Mapping) else {}
        return cls(
            max_pages=_bounded_int(values.get("max_pages"), _MAX_PAGES_CEILING, DEFAULT_MAX_PAGES),
            timeout_seconds=_bounded_seconds(
                values.get("conversion_timeout_seconds"),
                _MAX_TIMEOUT_CEILING,
                DEFAULT_TIMEOUT_SECONDS,
            ),
        )


@dataclass(frozen=True, slots=True)
class ImageFile:
    """One image of a ZIP, already read and bounded; `name` is only used to order the pages."""

    name: str
    data: bytes
    media_type: str


@dataclass(frozen=True, slots=True)
class ZipEntry:
    """What the central directory of a ZIP says of an entry (it can lie: the reader also counts
    what it really decompresses)."""

    name: str
    compressed_size: int
    uncompressed_size: int
    is_directory: bool = False
    unix_mode: int = 0  # `external_attr >> 16`


class OfficeConverter(Protocol):
    async def version(self) -> str:
        """Exact version of the engine (`conversion_engine`). Raises `RuntimeError` if it cannot
        be used (a defect of the image, not of the document)."""
        ...

    async def to_pdf(self, data: bytes, media_type: str, *, timeout_seconds: float) -> bytes:
        """Raises `ConversionError`."""
        ...


class PdfSplitter(Protocol):
    @property
    def library_version(self) -> str: ...

    async def split(
        self, pdf: bytes, *, max_pages: int, timeout_seconds: float | None = None
    ) -> tuple[bytes, ...]:
        """One single-page PDF per page. Raises `ConversionError` (`encrypted`, `unreadable`,
        `too_many_pages`, `timeout`)."""
        ...


class ImageImporter(Protocol):
    """Images, ZIPs of images and the macro gate, each in a process of its own."""

    async def check(self, image: bytes, *, timeout_seconds: float | None = None) -> str:
        """The real media type of an image that is a single page. Raises `ConversionError`."""
        ...

    async def check_no_macros(
        self, office_file: bytes, *, timeout_seconds: float | None = None
    ) -> None:
        """Raises `ConversionError("macros_present")` if the file carries a macro (ADR 0049)."""
        ...

    async def read(
        self, archive: bytes, *, max_pages: int, timeout_seconds: float | None = None
    ) -> tuple[ImageFile, ...]:
        """The images in natural order. Raises `ConversionError` (`zip_*`, `unreadable`)."""
        ...


def plan_for(media_type: str) -> ConversionKind:
    """How an import of this real type is converted; `unsupported` for what an import refuses."""
    if media_type not in allowed_media_types(UploadPurpose.IMPORT):
        raise ConversionError("unsupported")
    if media_type in _OFFICE_EXTENSIONS:
        return ConversionKind.OFFICE
    if media_type == "application/pdf":
        return ConversionKind.PDF
    if media_type == "application/zip":
        return ConversionKind.ZIP_IMAGES
    return ConversionKind.IMAGE


def office_extension(media_type: str) -> str:
    """The extension given to the copy LibreOffice opens: it comes from the verified type, never
    from the name the member chose."""
    try:
        return _OFFICE_EXTENSIONS[media_type]
    except KeyError:
        raise ConversionError("unsupported") from None


def natural_key(name: str) -> tuple[tuple[int, int | str], ...]:
    """Order of the pages of a ZIP: `p2.png` before `p10.png`, case ignored, full path compared.
    Ties (same name up to case) fall back to the exact name, so the order is total."""
    parts = _DIGITS.split(name.casefold())
    key: list[tuple[int, int | str]] = [
        (0, int(part)) if part.isdigit() else (1, part) for part in parts if part != ""
    ]
    key.append((2, name))
    return tuple(key)


def _unsafe(name: str) -> bool:
    normalised = name.replace("\\", "/")
    return (
        normalised.startswith("/")
        or re.match(r"^[A-Za-z]:", normalised) is not None
        or ".." in normalised.split("/")
        or "\x00" in name
    )


def check_zip_entries(entries: Sequence[ZipEntry], *, max_pages: int) -> tuple[str, ...]:
    """SEC-09: the names of the images, in page order, or a `ConversionError`.

    At most 1 000 entries, 2 GiB once decompressed, ratio at most 100, no nested archive, no
    absolute path or `..`, no symbolic link; only images count and anything else fails the import.
    Directories are not content and are ignored."""
    if len(entries) > ZIP_MAX_ENTRIES:
        raise ConversionError("zip_too_many_entries")
    total = 0
    images: list[str] = []
    for entry in entries:
        if _unsafe(entry.name):
            raise ConversionError("zip_unsafe_path")
        if entry.unix_mode & 0o170000 == _SYMLINK_MODE:
            raise ConversionError("zip_symlink")
        total += entry.uncompressed_size
        if total > ZIP_MAX_UNCOMPRESSED:
            raise ConversionError("zip_too_large")
        if entry.uncompressed_size > ZIP_MAX_RATIO * max(entry.compressed_size, 1):
            raise ConversionError("zip_ratio")
        if entry.is_directory:
            continue
        extension = posixpath.splitext(entry.name)[1].casefold()
        if extension in _ARCHIVE_EXTENSIONS:
            raise ConversionError("zip_nested")
        if extension not in _IMAGE_EXTENSIONS:
            raise ConversionError("zip_unsupported_entry")
        images.append(entry.name)
    if not images:
        raise ConversionError("zip_empty")
    if len(images) > max_pages:
        raise ConversionError("too_many_pages")
    return tuple(sorted(images, key=natural_key))
