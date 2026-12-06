"""Upload announcement rules (E3.3a; SECURITY_MODEL §12.2, SEC-07, SEC-08)."""

from __future__ import annotations

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.ingestion.domain.uploads import (
    MAX_PARTS,
    MIB,
    MIN_PART_BYTES,
    UploadPurpose,
    allowed_media_types,
    part_size_for,
    validate_announcement,
)

OOXML = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def refused(purpose: UploadPurpose, media_type: str, size: int) -> ErrorCode:
    with pytest.raises(KimokoError) as caught:
        validate_announcement(purpose, media_type, size)
    return caught.value.code


@pytest.mark.parametrize(
    ("purpose", "media_type", "size"),
    [
        (UploadPurpose.BLOCK_FILE, "image/tiff", 200 * MIB),
        (UploadPurpose.BLOCK_FILE, "application/pdf", 500 * MIB),
        (UploadPurpose.BLOCK_FILE, "audio/flac", 200 * MIB),
        (UploadPurpose.IMPORT, OOXML, 100 * MIB),
        (UploadPurpose.IMPORT, "application/zip", 1024 * MIB),
        (UploadPurpose.CONSENT_PROOF, "image/png", 50 * MIB),
    ],
)
def test_allowed_types_up_to_their_limit(purpose: UploadPurpose, media_type: str, size: int):
    validate_announcement(purpose, media_type, size)
    assert refused(purpose, media_type, size + 1) is ErrorCode.FILE_TOO_LARGE


@pytest.mark.parametrize(
    "media_type",
    [
        "image/svg+xml",
        "text/html",
        "image/heic",
        "video/mp4",
        "application/x-msdownload",
        "application/javascript",
        "application/x-rar-compressed",
        "application/octet-stream",
    ],
)
@pytest.mark.parametrize("purpose", list(UploadPurpose))
def test_dangerous_or_unlisted_types_are_refused_for_every_purpose(
    purpose: UploadPurpose, media_type: str
):
    assert refused(purpose, media_type, 10) is ErrorCode.UNSUPPORTED_MEDIA_TYPE
    assert media_type not in allowed_media_types(purpose)


def test_a_type_is_allowed_only_for_its_purposes():
    assert refused(UploadPurpose.BLOCK_FILE, OOXML, 10) is ErrorCode.UNSUPPORTED_MEDIA_TYPE
    assert refused(UploadPurpose.CONSENT_PROOF, "audio/wav", 10) is ErrorCode.UNSUPPORTED_MEDIA_TYPE
    assert refused(UploadPurpose.BLOCK_FILE, "application/zip", 10) is (
        ErrorCode.UNSUPPORTED_MEDIA_TYPE
    )


def test_an_empty_upload_is_refused():
    assert refused(UploadPurpose.BLOCK_FILE, "image/png", 0) is ErrorCode.VALIDATION_ERROR


def test_parts_are_5_mib_then_grow_to_stay_under_10_000():
    assert part_size_for(1) == MIN_PART_BYTES
    assert part_size_for(MIN_PART_BYTES * MAX_PARTS) == MIN_PART_BYTES
    big = 1024 * MIB
    assert part_size_for(big) == MIN_PART_BYTES
    huge = 100 * 1024 * MIB  # 100 GiB
    size = part_size_for(huge)
    assert size % MIB == 0
    assert -(-huge // size) <= MAX_PARTS
