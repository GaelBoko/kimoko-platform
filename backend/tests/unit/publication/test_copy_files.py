"""The files of a public copy and the checks replayed on them (E11.2c1; INV-11; ADR 0062 §5)."""

from __future__ import annotations

import dataclasses
import hashlib
from datetime import date
from uuid import UUID

import pytest

from kimoko.modules.publication.domain.checks import CheckOutcome
from kimoko.modules.publication.domain.copy_files import (
    CLEANING_POLICY_VERSION,
    REPLAYED_CHECKS,
    TEXT_MEDIA_TYPES,
    PublicCopyError,
    PublicFile,
    PublicFileKind,
    ReplayFinding,
    replay_checks,
    require_clean,
)
from tests.fixtures.dirty_files import dirty_pdf, exif_jpeg, plain_pdf, plain_webp

PAGE = UUID(int=1)
BLOCK = UUID(int=2)
TODAY = date(2026, 12, 23)
PDF = "application/pdf"
WEBP = "image/webp"


def _pdf(data: bytes) -> PublicFile:
    return PublicFile.of(PublicFileKind.PUBLIC_COPY, data, PDF, page_count=1)


def _webp(data: bytes) -> PublicFile:
    return PublicFile.of(PublicFileKind.THUMBNAIL, data, WEBP)


def test_a_public_file_carries_the_sha256_of_its_bytes() -> None:
    data = plain_pdf()
    made = PublicFile.of(
        PublicFileKind.PUBLIC_COPY,
        data,
        PDF,
        block_id=BLOCK,
        page_count=1,
        reused_archival_file=True,
    )
    assert made.sha256 == hashlib.sha256(data).hexdigest()
    assert (made.block_id, made.page_count, made.reused_archival_file) == (BLOCK, 1, True)


def test_by_default_a_file_belongs_to_the_page_and_is_not_the_archived_one() -> None:
    made = _webp(plain_webp())
    assert (made.block_id, made.page_count, made.reused_archival_file) == (None, None, False)


def test_the_kinds_are_those_of_public_representation() -> None:
    assert {kind.value for kind in PublicFileKind} == {
        "public_copy",
        "light_copy",
        "thumbnail",
        "public_text",
        "word_positions",
    }


def test_the_cleaning_policy_and_the_replayed_checks() -> None:
    assert CLEANING_POLICY_VERSION == 1
    assert REPLAYED_CHECKS == ("security.formats", "hidden_metadata.strip")


@pytest.mark.parametrize("made", [_pdf(plain_pdf()), _webp(plain_webp())])
def test_a_clean_file_has_nothing_to_say(made: PublicFile) -> None:
    assert replay_checks(PAGE, [made], TODAY) == ()
    require_clean(PAGE, [made], TODAY)  # does not raise


def test_nothing_to_replay_on_no_file() -> None:
    assert replay_checks(PAGE, [], TODAY) == ()


def test_active_content_in_a_pdf_fails_the_formats() -> None:
    findings = replay_checks(PAGE, [_pdf(dirty_pdf())], TODAY)
    assert ReplayFinding("security.formats", CheckOutcome.FAILED, 0) in findings


def test_a_type_that_is_not_allowed_fails_the_formats() -> None:
    text = PublicFile.of(PublicFileKind.PUBLIC_COPY, b"plain text, not a PDF\n" * 4, PDF)
    findings = replay_checks(PAGE, [text], TODAY)
    assert ReplayFinding("security.formats", CheckOutcome.FAILED, 0) in findings


def test_an_attachment_is_hidden_metadata_on_a_public_copy() -> None:
    findings = replay_checks(PAGE, [_pdf(dirty_pdf())], TODAY)
    assert ReplayFinding("hidden_metadata.strip", CheckOutcome.UNCERTAIN, 0) in findings


def test_the_exif_of_an_image_is_hidden_metadata() -> None:
    jpeg = PublicFile.of(PublicFileKind.LIGHT_COPY, exif_jpeg(), "image/jpeg", block_id=BLOCK)
    findings = replay_checks(PAGE, [jpeg], TODAY)
    assert findings == (ReplayFinding("hidden_metadata.strip", CheckOutcome.UNCERTAIN, 0),)


def test_a_hash_that_does_not_match_the_bytes_fails_the_integrity() -> None:
    altered = dataclasses.replace(_webp(plain_webp()), sha256="0" * 64)
    assert replay_checks(PAGE, [altered], TODAY) == (
        ReplayFinding("integrity.hash", CheckOutcome.FAILED, 0),
    )


def test_each_finding_names_the_file_it_is_about() -> None:
    files = [
        _webp(plain_webp()),
        _pdf(plain_pdf()),
        PublicFile.of(PublicFileKind.LIGHT_COPY, exif_jpeg(), "image/jpeg"),
        dataclasses.replace(_webp(plain_webp()), sha256="f" * 64),
    ]
    findings = replay_checks(PAGE, files, TODAY)
    assert {f.file_index for f in findings} == {2, 3}
    assert ReplayFinding("hidden_metadata.strip", CheckOutcome.UNCERTAIN, 2) in findings
    assert ReplayFinding("integrity.hash", CheckOutcome.FAILED, 3) in findings


def test_require_clean_refuses_the_copy_with_the_findings() -> None:
    with pytest.raises(PublicCopyError) as caught:
        require_clean(PAGE, [_webp(plain_webp()), _pdf(dirty_pdf())], TODAY)
    assert caught.value.code == "checks_not_passed"
    assert caught.value.findings == replay_checks(
        PAGE, [_webp(plain_webp()), _pdf(dirty_pdf())], TODAY
    )
    assert {f.file_index for f in caught.value.findings} == {1}


def test_a_refusal_says_codes_and_outcomes_never_a_value_of_the_file() -> None:
    with pytest.raises(PublicCopyError) as caught:
        require_clean(PAGE, [_pdf(dirty_pdf())], TODAY)
    assert "canari" not in repr(caught.value.findings)
    assert "canari" not in str(caught.value)


# E11.2c2 (ADR 0070): the text files are made from our own strings, only type and hash are checked.

TEXT = "text/plain; charset=utf-8"
JSON = "application/json"


def _text(data: bytes = "Texte public du marché".encode(), media_type: str = TEXT) -> PublicFile:
    return PublicFile.of(PublicFileKind.PUBLIC_TEXT, data, media_type)


def _positions(data: bytes = b'{"blocks":[],"version":1}', media_type: str = JSON) -> PublicFile:
    return PublicFile.of(PublicFileKind.WORD_POSITIONS, data, media_type)


def test_the_text_media_types_are_fixed() -> None:
    assert TEXT_MEDIA_TYPES == {
        PublicFileKind.PUBLIC_TEXT: TEXT,
        PublicFileKind.WORD_POSITIONS: JSON,
    }


def test_the_text_files_pass_without_inspection() -> None:
    assert replay_checks(PAGE, [_text(), _positions()], TODAY) == ()
    require_clean(PAGE, [_text(), _positions()], TODAY)


@pytest.mark.parametrize(
    "made",
    [
        _text(media_type="application/pdf"),
        _text(media_type="text/plain"),
        _positions(media_type=TEXT),
    ],
)
def test_a_text_file_with_another_type_fails_the_formats(made: PublicFile) -> None:
    assert replay_checks(PAGE, [made], TODAY) == (
        ReplayFinding("security.formats", CheckOutcome.FAILED, 0),
    )


def test_an_altered_text_file_fails_the_integrity() -> None:
    altered = dataclasses.replace(_text(), sha256="0" * 64)
    assert replay_checks(PAGE, [altered], TODAY) == (
        ReplayFinding("integrity.hash", CheckOutcome.FAILED, 0),
    )


def test_with_texts_and_media_mixed_the_findings_keep_the_original_indexes() -> None:
    found = replay_checks(
        PAGE, [_text(), _pdf(dirty_pdf()), _positions(), _webp(plain_webp())], TODAY
    )
    assert found
    assert {finding.file_index for finding in found} == {1}
    assert {finding.check for finding in found} == set(REPLAYED_CHECKS)
