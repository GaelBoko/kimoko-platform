"""Upload rules: purposes, allowed real types, size limits, part sizes (E3.3a; SECURITY_MODEL §12).

Pure. The announced type is checked here for an early refusal; the real type (magic bytes) decides
at verification (E3.3c). SVG, HTML, scripts, video and HEIC are absent on purpose (SEC-07, SEC-08):
what is not listed is refused. Limits are constants until an organisation setting adjusts them.
"""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Final

from kimoko.core.errors import ErrorCode, KimokoError

__all__ = [
    "MAX_PARTS",
    "MIN_PART_BYTES",
    "UploadPurpose",
    "allowed_media_types",
    "file_limit",
    "part_size_for",
    "validate_announcement",
]

MIB: Final = 1024 * 1024
MIN_PART_BYTES: Final = 5 * MIB  # S3 minimum for every part but the last
MAX_PARTS: Final = 10_000  # S3 maximum


class UploadPurpose(StrEnum):
    BLOCK_FILE = "block_file"
    IMPORT = "import"
    CONSENT_PROOF = "consent_proof"


_IMAGES: Final = frozenset({"image/jpeg", "image/png", "image/tiff", "image/webp"})
_AUDIO: Final = frozenset(
    {"audio/wav", "audio/flac", "audio/mpeg", "audio/ogg", "audio/webm", "audio/mp4"}
)
_PDF: Final = "application/pdf"
_OFFICE: Final = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.oasis.opendocument.text",
        "application/vnd.oasis.opendocument.spreadsheet",
        "application/vnd.oasis.opendocument.presentation",
        "application/msword",
        "application/vnd.ms-excel",
        "application/vnd.ms-powerpoint",
    }
)
_ZIP: Final = "application/zip"

_ALLOWED: Final[dict[UploadPurpose, frozenset[str]]] = {
    UploadPurpose.BLOCK_FILE: _IMAGES | _AUDIO | {_PDF},
    UploadPurpose.IMPORT: _OFFICE | _IMAGES | {_PDF, _ZIP},
    UploadPurpose.CONSENT_PROOF: frozenset({_PDF, "image/jpeg", "image/png"}),
}


def allowed_media_types(purpose: UploadPurpose) -> frozenset[str]:
    return _ALLOWED[purpose]


def file_limit(purpose: UploadPurpose, media_type: str) -> int:
    """Largest size in bytes for this purpose and type (SECURITY_MODEL §12.2)."""
    if purpose is UploadPurpose.CONSENT_PROOF:
        return 50 * MIB
    if media_type == _PDF:
        return 500 * MIB
    if media_type == _ZIP:
        return 1024 * MIB
    if media_type in _OFFICE:
        return 100 * MIB
    return 200 * MIB  # images and audio


def validate_announcement(purpose: UploadPurpose, media_type: str, size_bytes: int) -> None:
    """Early refusal of an upload announce (`POST /uploads`)."""
    if media_type not in _ALLOWED[purpose]:
        raise KimokoError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, {"media_type": media_type})
    if size_bytes <= 0:
        raise KimokoError(ErrorCode.VALIDATION_ERROR)
    limit = file_limit(purpose, media_type)
    if size_bytes > limit:
        raise KimokoError(ErrorCode.FILE_TOO_LARGE, {"max_bytes": limit})


def part_size_for(size_bytes: int) -> int:
    """5 MiB parts, larger when the file would need more than 10 000 of them."""
    needed = math.ceil(size_bytes / MAX_PARTS)
    return max(MIN_PART_BYTES, math.ceil(needed / MIB) * MIB)
