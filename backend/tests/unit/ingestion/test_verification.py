"""Type and ZIP decisions of the upload verification (E3.3c; SEC-07 to SEC-09)."""

from __future__ import annotations

import pytest

from kimoko.modules.ingestion.domain.uploads import UploadPurpose
from kimoko.modules.ingestion.domain.verification import (
    MAX_ZIP_ENTRIES,
    Rejection,
    ZipEntry,
    container_check_needed,
    extension_for,
    inspect_zip,
    resolve_media_type,
)

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.mark.parametrize(
    ("purpose", "announced", "detected"),
    [
        (UploadPurpose.BLOCK_FILE, "image/png", "image/png"),
        (UploadPurpose.BLOCK_FILE, "application/pdf", "application/pdf"),
        (UploadPurpose.BLOCK_FILE, "audio/wav", "audio/x-wav"),
        (UploadPurpose.BLOCK_FILE, "audio/mp4", "video/mp4"),
        (UploadPurpose.IMPORT, DOCX, "application/zip"),
        (UploadPurpose.IMPORT, DOCX, DOCX),
        (UploadPurpose.IMPORT, "application/msword", "application/x-ole-storage"),
        (UploadPurpose.IMPORT, "application/zip", "application/zip"),
    ],
)
def test_the_announced_type_agreeing_with_the_detected_one_is_kept(
    purpose: UploadPurpose, announced: str, detected: str
):
    assert resolve_media_type(purpose, announced, detected) == announced


@pytest.mark.parametrize(
    ("announced", "detected", "why"),
    [
        ("image/png", "image/svg+xml", Rejection.TYPE_NOT_ALLOWED),
        ("image/png", "text/html", Rejection.TYPE_NOT_ALLOWED),
        ("image/png", "image/heic", Rejection.TYPE_NOT_ALLOWED),
        ("image/png", "application/x-dosexec", Rejection.TYPE_NOT_ALLOWED),
        ("image/png", "application/pdf", Rejection.TYPE_MISMATCH),
        ("application/pdf", "image/png", Rejection.TYPE_MISMATCH),
        ("image/svg+xml", "image/svg+xml", Rejection.TYPE_NOT_ALLOWED),
        ("video/mp4", "video/mp4", Rejection.TYPE_NOT_ALLOWED),
        ("image/png", "application/zip", Rejection.TYPE_MISMATCH),
    ],
)
def test_a_forbidden_or_falsified_type_is_refused(announced: str, detected: str, why: Rejection):
    assert resolve_media_type(UploadPurpose.BLOCK_FILE, announced, detected) is why


def test_a_consent_proof_is_a_pdf_or_a_photo_only():
    assert (
        resolve_media_type(UploadPurpose.CONSENT_PROOF, DOCX, "application/zip")
        is Rejection.TYPE_NOT_ALLOWED
    )


def test_containers_and_extensions():
    assert container_check_needed("application/zip")
    assert container_check_needed(DOCX)
    assert not container_check_needed("application/pdf")
    assert extension_for("image/png") == "png"
    assert extension_for(DOCX) == "docx"


def _entry(name: str = "a.png", size: int = 1000, **flags: bool) -> ZipEntry:
    return ZipEntry(name, size, size // 2, **flags)


@pytest.mark.parametrize(
    ("entries", "why"),
    [
        ([_entry("../x.png")], Rejection.ZIP_UNSAFE_PATH),
        ([_entry("/x.png")], Rejection.ZIP_UNSAFE_PATH),
        ([_entry("C:\\x.png")], Rejection.ZIP_UNSAFE_PATH),
        ([_entry("a/../../x.png")], Rejection.ZIP_UNSAFE_PATH),
        ([_entry(is_symlink=True)], Rejection.ZIP_SYMLINK),
        ([_entry(is_encrypted=True)], Rejection.ZIP_ENCRYPTED),
        ([_entry("inner.zip")], Rejection.ZIP_NESTED_ARCHIVE),
        ([_entry("readme.txt")], Rejection.ZIP_FOREIGN_ENTRY),
        ([_entry(f"{i}.png") for i in range(MAX_ZIP_ENTRIES + 1)], Rejection.ZIP_TOO_MANY_ENTRIES),
        ([_entry(size=3 * 1024**3)], Rejection.ZIP_TOO_LARGE),
        ([_entry(size=10_000_000)], Rejection.ZIP_RATIO),
    ],
)
def test_an_unsafe_zip_is_refused(entries: list[ZipEntry], why: Rejection):
    assert inspect_zip(entries, archive_size=10_000, images_only=True) is why


def test_a_safe_zip_passes_and_an_office_file_may_hold_other_parts():
    safe = [_entry("a.png"), _entry("sub/b.JPG"), _entry("sub/", 0)]
    assert inspect_zip(safe, archive_size=10_000, images_only=True) is None
    parts = [_entry("[Content_Types].xml"), _entry("word/document.xml")]
    assert inspect_zip(parts, archive_size=10_000, images_only=False) is None
