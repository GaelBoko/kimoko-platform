"""What a finished upload must be to be kept (E3.3c; SECURITY_MODEL §12.2, §12.3; SEC-07 to SEC-09).

Pure: the real type comes from `libmagic` (done by the service), the ZIP entries from `zipfile`;
the decisions are here. Whatever is not listed is refused: SVG, HTML, scripts, video, HEIC,
archives other than ZIP, password-protected documents.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Final

from kimoko.modules.ingestion.domain.uploads import UploadPurpose, allowed_media_types

__all__ = [
    "MAX_ZIP_ENTRIES",
    "MAX_ZIP_RATIO",
    "MAX_ZIP_UNCOMPRESSED",
    "Rejection",
    "ZipEntry",
    "container_check_needed",
    "extension_for",
    "inspect_zip",
    "resolve_media_type",
]

MAX_ZIP_ENTRIES: Final = 1000
MAX_ZIP_UNCOMPRESSED: Final = 2 * 1024**3  # 2 GiB
MAX_ZIP_RATIO: Final = 100

_ZIP: Final = "application/zip"
_PDF: Final = "application/pdf"

# What libmagic calls the same container or codec, by announced type.
_ALIASES: Final[dict[str, str]] = {
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/vnd.wave": "audio/wav",
    "audio/x-flac": "audio/flac",
    "audio/x-mpeg": "audio/mpeg",
    "audio/mp3": "audio/mpeg",
    "application/ogg": "audio/ogg",
    "audio/x-m4a": "audio/mp4",
    "image/x-tiff": "image/tiff",
}
# A browser's `audio/mp4` and `audio/webm` recordings are audio-only video containers: libmagic
# cannot tell them apart from a video, so the announced audio type is kept for these two.
_AUDIO_CONTAINERS: Final[dict[str, str]] = {"video/mp4": "audio/mp4", "video/webm": "audio/webm"}
# Office formats are ZIP (OOXML, ODF) or OLE2 (doc, xls, ppt) containers to libmagic.
_ZIP_OFFICE: Final = frozenset({_ZIP, "application/x-tika-ooxml", "application/vnd.ms-office"})
_OLE_OFFICE: Final = frozenset(
    {
        "application/x-ole-storage",
        "application/CDFV2",
        "application/msword",
        "application/vnd.ms-excel",
        "application/vnd.ms-powerpoint",
    }
)
_LEGACY_OFFICE: Final = frozenset(
    {"application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint"}
)
_ZIP_IMAGES: Final = frozenset({"jpg", "jpeg", "png", "tif", "tiff", "webp"})
_NESTED_ARCHIVES: Final = frozenset({"zip", "7z", "rar", "tar", "gz", "bz2", "xz", "tgz", "jar"})
_EXTENSIONS: Final[dict[str, str]] = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/tiff": "tiff",
    "image/webp": "webp",
    "audio/wav": "wav",
    "audio/flac": "flac",
    "audio/mpeg": "mp3",
    "audio/ogg": "ogg",
    "audio/webm": "webm",
    "audio/mp4": "m4a",
    _PDF: "pdf",
    _ZIP: "zip",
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


class Rejection(StrEnum):
    """Why a finished upload is refused; logged as an identifier, never shown with content."""

    TYPE_NOT_ALLOWED = "type_not_allowed"
    TYPE_MISMATCH = "type_mismatch"
    ZIP_INVALID = "zip_invalid"
    ZIP_TOO_MANY_ENTRIES = "zip_too_many_entries"
    ZIP_TOO_LARGE = "zip_too_large"
    ZIP_RATIO = "zip_ratio"
    ZIP_UNSAFE_PATH = "zip_unsafe_path"
    ZIP_SYMLINK = "zip_symlink"
    ZIP_ENCRYPTED = "zip_encrypted"
    ZIP_NESTED_ARCHIVE = "zip_nested_archive"
    ZIP_FOREIGN_ENTRY = "zip_foreign_entry"


@dataclass(frozen=True, slots=True)
class ZipEntry:
    name: str
    size: int
    compressed_size: int
    is_symlink: bool = False
    is_encrypted: bool = False


def resolve_media_type(purpose: UploadPurpose, announced: str, detected: str) -> str | Rejection:
    """The type to keep, or why not. The detected (magic bytes) type decides; the announced one
    only has to agree with it (a renamed file is refused, SEC-07)."""
    allowed = allowed_media_types(purpose)
    if announced not in allowed:
        return Rejection.TYPE_NOT_ALLOWED
    real = _ALIASES.get(detected, detected)
    if announced in _AUDIO_CONTAINERS.values() and _AUDIO_CONTAINERS.get(real) == announced:
        return announced
    if real == announced:
        return announced
    if announced in _LEGACY_OFFICE and real in _OLE_OFFICE:
        return announced
    if announced in _extensions_of_office() and real in _ZIP_OFFICE:
        return announced  # the container is inspected afterwards (`inspect_zip`)
    if real not in allowed and real not in _ZIP_OFFICE | _OLE_OFFICE:
        return Rejection.TYPE_NOT_ALLOWED  # SVG, HTML, HEIC, executables, video...
    return Rejection.TYPE_MISMATCH


def _extensions_of_office() -> frozenset[str]:
    return frozenset(
        media_type
        for media_type, extension in _EXTENSIONS.items()
        if extension in {"docx", "xlsx", "pptx", "odt", "ods", "odp"}
    )


def container_check_needed(media_type: str) -> bool:
    """ZIP and OOXML/ODF are ZIP containers: their entries are inspected (SEC-09)."""
    return media_type == _ZIP or media_type in _extensions_of_office()


def extension_for(media_type: str) -> str:
    return _EXTENSIONS.get(media_type, "bin")


def inspect_zip(
    entries: Iterable[ZipEntry], *, archive_size: int, images_only: bool
) -> Rejection | None:
    """SECURITY_MODEL §12.3: at most 1 000 entries, 2 GiB uncompressed, ratio <= 100, no nested
    archive, no absolute or `..` path, no symbolic link, no password; a plain ZIP holds only
    allowed images (`images_only`); OOXML and ODF hold their own parts."""
    listed = list(entries)
    if len(listed) > MAX_ZIP_ENTRIES:
        return Rejection.ZIP_TOO_MANY_ENTRIES
    total = 0
    for entry in listed:
        if entry.is_encrypted:
            return Rejection.ZIP_ENCRYPTED
        if entry.is_symlink:
            return Rejection.ZIP_SYMLINK
        if _unsafe(entry.name):
            return Rejection.ZIP_UNSAFE_PATH
        total += entry.size
        extension = PurePosixPath(entry.name).suffix.lower().lstrip(".")
        if entry.name.endswith("/"):
            continue
        if extension in _NESTED_ARCHIVES:
            return Rejection.ZIP_NESTED_ARCHIVE
        if images_only and extension not in _ZIP_IMAGES:
            return Rejection.ZIP_FOREIGN_ENTRY
    if total > MAX_ZIP_UNCOMPRESSED:
        return Rejection.ZIP_TOO_LARGE
    if total > MAX_ZIP_RATIO * max(archive_size, 1):
        return Rejection.ZIP_RATIO
    return None


def _unsafe(name: str) -> bool:
    normalised = name.replace("\\", "/")
    return (
        not normalised
        or normalised.startswith("/")
        or (len(normalised) > 1 and normalised[1] == ":")
        or ".." in normalised.split("/")
    )
