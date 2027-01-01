"""Buckets, file vocabulary and content-addressed object keys (DATABASE_DESIGN.md §7, DB-06/07).

Pure: no I/O. A key names its content (`{sha256}`): writing the same content twice targets the same
object, which makes retries idempotent and the archive write-once (INV-1).
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Final
from uuid import UUID

__all__ = [
    "Bucket",
    "FileRole",
    "ScanState",
    "content_key",
    "is_sha256",
    "is_valid_key",
    "object_context",
]

_SHA256: Final = re.compile(r"^[0-9a-f]{64}$")
_EXTENSION: Final = re.compile(r"^[a-z0-9]{1,10}$")


class Bucket(StrEnum):
    WORKING = "working"
    ARCHIVE = "archive"
    DERIVATIVES = "derivatives"


class FileRole(StrEnum):
    BLOCK_FILE = "block_file"
    ARCHIVAL_RENDITION = "archival_rendition"
    IMPORT_ORIGINAL = "import_original"
    IMPORT_RENDITION = "import_rendition"
    MANIFEST = "manifest"
    OCR_HOCR = "ocr_hocr"
    OCR_ALTO = "ocr_alto"
    WORD_POSITIONS = "word_positions"
    TRANSCRIPT = "transcript"
    THUMBNAIL = "thumbnail"
    LIGHT_COPY = "light_copy"
    CONSENT_PROOF = "consent_proof"
    CHECK_EVIDENCE = "check_evidence"
    EXPORT_PACKAGE = "export_package"  # the encrypted ZIP of a document export (E13.4, ADR 0093)


class ScanState(StrEnum):
    PENDING = "pending"
    SCANNING = "scanning"
    CLEAN = "clean"
    INFECTED = "infected"
    HASH_MISMATCH = "hash_mismatch"
    REJECTED_TYPE = "rejected_type"

    @property
    def is_final(self) -> bool:
        return self not in (ScanState.PENDING, ScanState.SCANNING)


def is_sha256(value: str) -> bool:
    return _SHA256.fullmatch(value) is not None


def is_valid_key(key: str) -> bool:
    """Relative, non-empty, no `..` segment (same rule as `ck_file_object_key`)."""
    return bool(key) and not key.startswith("/") and ".." not in key.split("/")


def content_key(
    organization_id: UUID,
    *scope: UUID,
    role: FileRole,
    sha256: str,
    extension: str,
) -> str:
    """`{org_id}[/{document_id}/{page_id}]/{role}/{sha256}.{ext}` (DATABASE_DESIGN.md §7)."""
    if not is_sha256(sha256):
        raise ValueError("sha256 must be 64 lowercase hex characters")
    extension = extension.lower().lstrip(".")
    if not _EXTENSION.fullmatch(extension):
        raise ValueError("extension must be 1 to 10 lowercase letters or digits")
    return "/".join([str(organization_id), *map(str, scope), role.value, f"{sha256}.{extension}"])


def object_context(bucket: Bucket, key: str) -> bytes:
    """What the envelope authenticates with the content (`docs/storage-format.md`): an object
    copied under another key no longer decrypts."""
    return f"{bucket.value}/{key}".encode()
