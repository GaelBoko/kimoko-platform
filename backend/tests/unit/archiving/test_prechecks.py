"""Checks before archiving (E5.1; R5, DOMAIN_MODEL §8.3 and §9.5, INV-11, ADR 0032)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kimoko.core import i18n
from kimoko.modules.archiving.domain.prechecks import (
    CHECK_CODES,
    MESSAGE_KEYS,
    CheckOutcome,
    PrecheckBlock,
    PrecheckConsent,
    PrecheckFile,
    PrecheckPage,
    PrecheckResult,
    can_archive,
    run_prechecks,
)

BLOCK = UUID(int=1)
OTHER = UUID(int=2)
PAGE = PrecheckPage(
    title="Le marché de 1958",
    date_precision="year",
    date_start=date(1958, 1, 1),
    author_label="Collecte communautaire",
    unsourced_accepted=False,
)


def text_block(
    block_id: UUID = BLOCK, *, sensitivity: str = "none", source: bool = True, **changes: object
) -> PrecheckBlock:
    block = PrecheckBlock(block_id, "text", sensitivity, False, "Bonjour", source, None)
    return replace(block, **changes)  # type: ignore[arg-type]


def file_block(kind: str, media_type: str, scan_state: str = "clean") -> PrecheckBlock:
    return PrecheckBlock(
        OTHER, kind, "none", False, None, True, PrecheckFile(media_type, scan_state)
    )


def consent(**changes: object) -> PrecheckConsent:
    base = PrecheckConsent(BLOCK, "person", "image_rights", "archive_only", False, True)
    return replace(base, **changes)  # type: ignore[arg-type]


def result(
    code: str,
    page: PrecheckPage = PAGE,
    blocks: Sequence[PrecheckBlock] | None = None,
    consents: Sequence[PrecheckConsent] = (),
) -> PrecheckResult:
    chosen = (text_block(),) if blocks is None else blocks
    found = {r.code: r for r in run_prechecks(page, chosen, consents)}
    return found[code]


def test_a_complete_page_passes_the_seven_checks_in_the_documented_order() -> None:
    results = run_prechecks(PAGE, (text_block(),), ())
    assert tuple(r.code for r in results) == CHECK_CODES
    assert all(r.outcome is CheckOutcome.PASSED and r.message_key is None for r in results)
    assert can_archive(results)


def test_each_check_fails_alone() -> None:
    cases = {
        "title_present": replace(PAGE, title="  "),
        "date_or_undated": replace(PAGE, date_start=None),
        "author_present": replace(PAGE, author_label=" "),
    }
    for code, page in cases.items():
        results = run_prechecks(page, (text_block(),), ())
        assert [r.code for r in results if r.outcome is not CheckOutcome.PASSED] == [code]
        assert not can_archive(results)


def test_undated_is_an_answer() -> None:
    page = replace(PAGE, date_precision="undated", date_start=None)
    assert result("date_or_undated", page).outcome is CheckOutcome.PASSED


def test_an_unknown_precision_is_an_error_not_a_success() -> None:
    page = replace(PAGE, date_precision="century")
    assert result("date_or_undated", page).outcome is CheckOutcome.ERROR


def test_a_block_without_source_fails_unless_the_page_accepts_unsourced() -> None:
    bare = text_block(source=False)
    failed = result("source_or_unsourced_accepted", blocks=(text_block(OTHER), bare))
    assert failed.outcome is CheckOutcome.FAILED
    assert failed.block_ids == (BLOCK,)
    assert failed.params == {"count": 1}
    accepted = replace(PAGE, unsourced_accepted=True)
    assert result("source_or_unsourced_accepted", accepted, (bare,)).outcome is CheckOutcome.PASSED


@pytest.mark.parametrize("sensitivity", ["none", "personal_data", "restricted"])
def test_a_free_sensitivity_needs_no_consent(sensitivity: str) -> None:
    blocks = (text_block(sensitivity=sensitivity),)
    assert result("rights_and_consents", blocks=blocks).outcome is CheckOutcome.PASSED


def test_an_identifiable_person_needs_a_valid_consent_of_a_person() -> None:
    blocks = (text_block(sensitivity="identifiable_person"),)
    assert result("rights_and_consents", blocks=blocks).outcome is CheckOutcome.FAILED
    for refused in (
        consent(valid=False),
        consent(subject_kind="community"),
        consent(block_id=OTHER),
    ):
        assert result("rights_and_consents", blocks=blocks, consents=(refused,)).outcome is (
            CheckOutcome.FAILED
        )
    for accepted in (consent(), consent(block_id=None)):  # of the block, or of the page
        assert result("rights_and_consents", blocks=blocks, consents=(accepted,)).outcome is (
            CheckOutcome.PASSED
        )


def test_a_community_knowledge_needs_a_consent_of_a_community_with_proof() -> None:
    blocks = (text_block(sensitivity="community_knowledge"),)
    no_proof = consent(subject_kind="community", has_proof=False)
    with_proof = consent(subject_kind="community", has_proof=True)
    assert result("rights_and_consents", blocks=blocks, consents=(no_proof,)).outcome is (
        CheckOutcome.FAILED
    )
    assert result(
        "rights_and_consents", blocks=blocks, consents=(consent(has_proof=True),)
    ).outcome is (CheckOutcome.FAILED)  # a person is not a community
    assert result("rights_and_consents", blocks=blocks, consents=(with_proof,)).outcome is (
        CheckOutcome.PASSED
    )


def test_a_sacred_knowledge_needs_the_request_and_a_fpic_consent_of_the_block() -> None:
    fpic = consent(
        subject_kind="community",
        consent_type="community_fpic",
        has_proof=True,
        scope="archive_only",
    )
    asked = (text_block(sensitivity="sacred", sacred_archive_requested=True),)
    not_asked = (text_block(sensitivity="sacred"),)

    def outcome(blocks: Sequence[PrecheckBlock], *consents: PrecheckConsent) -> CheckOutcome:
        return result("rights_and_consents", blocks=blocks, consents=consents).outcome

    assert outcome(asked, fpic) is CheckOutcome.PASSED
    assert outcome(not_asked, fpic) is CheckOutcome.FAILED
    assert outcome(asked) is CheckOutcome.FAILED
    assert (
        outcome(asked, replace(fpic, scope="archive_and_publish")) is CheckOutcome.FAILED
    )  # INV-12
    assert outcome(asked, replace(fpic, valid=False)) is CheckOutcome.FAILED
    assert outcome(asked, replace(fpic, consent_type="image_rights")) is CheckOutcome.FAILED
    assert outcome(asked, replace(fpic, block_id=None)) is CheckOutcome.FAILED  # page-level: no


@pytest.mark.parametrize(
    ("block", "expected"),
    [
        (file_block("image", "image/png"), CheckOutcome.PASSED),
        (file_block("pdf", "application/pdf"), CheckOutcome.PASSED),
        (file_block("audio", "audio/flac"), CheckOutcome.PASSED),
        (file_block("pdf", "image/png"), CheckOutcome.FAILED),
        (file_block("image", "application/pdf"), CheckOutcome.FAILED),
        (file_block("image", "image/png", "infected"), CheckOutcome.FAILED),
        (file_block("image", "image/png", "hash_mismatch"), CheckOutcome.FAILED),
        (file_block("image", "image/png", "rejected_type"), CheckOutcome.FAILED),
        (file_block("image", "image/png", "pending"), CheckOutcome.UNCERTAIN),
        (file_block("image", "image/png", "scanning"), CheckOutcome.UNCERTAIN),
        (replace(file_block("image", "image/png"), file=None), CheckOutcome.ERROR),
    ],
)
def test_a_file_must_be_clean_and_of_the_type_of_its_block(
    block: PrecheckBlock, expected: CheckOutcome
) -> None:
    found = result("files_clean", blocks=(text_block(), block))
    assert found.outcome is expected
    assert found.block_ids == (() if expected is CheckOutcome.PASSED else (OTHER,))
    assert not can_archive(run_prechecks(PAGE, (text_block(), block), ())) or (
        expected is CheckOutcome.PASSED
    )


def test_a_refusal_outranks_a_doubt_which_outranks_a_failure_to_look() -> None:
    infected = replace(file_block("image", "image/png", "infected"), id=UUID(int=3))
    scanning = replace(file_block("image", "image/png", "scanning"), id=UUID(int=4))
    unknown = replace(file_block("image", "image/png"), id=UUID(int=5), file=None)
    assert (
        result("files_clean", blocks=(scanning, unknown, infected)).outcome is CheckOutcome.FAILED
    )
    assert result("files_clean", blocks=(scanning, unknown)).outcome is CheckOutcome.ERROR
    assert result("files_clean", blocks=(scanning,)).outcome is CheckOutcome.UNCERTAIN


def test_a_page_needs_some_content() -> None:
    assert result("at_least_one_block", blocks=()).outcome is CheckOutcome.FAILED
    empty = text_block(text_plain="  \n")
    assert result("at_least_one_block", blocks=(empty,)).outcome is CheckOutcome.FAILED
    assert result("at_least_one_block", blocks=(empty, text_block(OTHER))).outcome is (
        CheckOutcome.PASSED
    )
    assert result("at_least_one_block", blocks=(file_block("pdf", "application/pdf"),)).outcome is (
        CheckOutcome.PASSED
    )


def test_nothing_checked_is_not_a_success() -> None:
    assert not can_archive(())


@pytest.mark.parametrize("outcome", [o for o in CheckOutcome if o is not CheckOutcome.PASSED])
def test_a_single_check_that_is_not_passed_blocks_archiving(outcome: CheckOutcome) -> None:
    results = (*run_prechecks(PAGE, (text_block(),), ()), PrecheckResult("pdfa_valid", outcome))
    assert not can_archive(results)  # INV-11, whatever the extra check is
    assert can_archive((*results[:-1], PrecheckResult("pdfa_valid", CheckOutcome.PASSED)))


@pytest.mark.parametrize("locale", i18n.SUPPORTED_LOCALES)
def test_every_message_is_in_both_catalogues(locale: str) -> None:
    assert i18n.catalogue_keys(locale) >= MESSAGE_KEYS
    for key in MESSAGE_KEYS:
        assert i18n.translate(key, locale, count=2) != key


_pages = st.builds(
    PrecheckPage,
    title=st.sampled_from(["", " ", "Titre"]),
    date_precision=st.sampled_from(["undated", "day", "month", "year", "decade", "century"]),
    date_start=st.none() | st.just(date(1958, 1, 1)),
    author_label=st.none() | st.sampled_from(["", " ", "Auteur"]),
    unsourced_accepted=st.booleans(),
)
_files = st.none() | st.builds(
    PrecheckFile,
    media_type=st.none()
    | st.sampled_from(["image/png", "application/pdf", "audio/flac", "text/x"]),
    scan_state=st.sampled_from(
        ["pending", "scanning", "clean", "infected", "hash_mismatch", "rejected_type"]
    ),
)
_blocks = st.builds(
    PrecheckBlock,
    id=st.uuids(),
    type=st.sampled_from(["text", "image", "pdf", "audio"]),
    sensitivity=st.sampled_from(
        [
            "none",
            "personal_data",
            "identifiable_person",
            "community_knowledge",
            "restricted",
            "sacred",
        ]
    ),
    sacred_archive_requested=st.booleans(),
    text_plain=st.none() | st.sampled_from(["", " ", "Texte"]),
    has_source=st.booleans(),
    file=_files,
)
_consents = st.builds(
    PrecheckConsent,
    block_id=st.none() | st.uuids(),
    subject_kind=st.sampled_from(["person", "community"]),
    consent_type=st.sampled_from(["image_rights", "community_fpic", "other"]),
    scope=st.sampled_from(["archive_only", "archive_and_publish", "educational_use"]),
    has_proof=st.booleans(),
    valid=st.booleans(),
)


@given(_pages, st.lists(_blocks, max_size=5), st.lists(_consents, max_size=4))
def test_a_page_is_archivable_only_if_every_requirement_holds(
    page: PrecheckPage, blocks: list[PrecheckBlock], consents: list[PrecheckConsent]
) -> None:
    results = run_prechecks(page, blocks, consents)
    assert tuple(r.code for r in results) == CHECK_CODES
    assert all((r.message_key is None) == (r.outcome is CheckOutcome.PASSED) for r in results)
    if can_archive(results):
        # Necessary conditions, read straight from R5: nothing incomplete is ever archivable.
        assert page.title.strip()
        assert (page.author_label or "").strip()
        assert page.date_precision == "undated" or page.date_start is not None
        assert blocks
        assert page.unsourced_accepted or all(b.has_source for b in blocks)
        for block in blocks:
            if block.type != "text":
                assert block.file is not None
                assert block.file.scan_state == "clean"
            if block.sensitivity == "sacred":
                assert block.sacred_archive_requested
                assert any(c.block_id == block.id and c.valid for c in consents)
            if block.sensitivity in {"identifiable_person", "community_knowledge"}:
                assert any(c.valid and c.block_id in (None, block.id) for c in consents)
