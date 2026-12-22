"""The rules that read the files: `integrity.hash`, `security.formats`, `hidden_metadata.strip`
(E10.3c2, ADR 0063; INV-11, DB-17)."""

from __future__ import annotations

from datetime import date

from kimoko.core.ids import new_id
from kimoko.modules.publication.domain.checking import (
    CheckContext,
    FileExamination,
    PageExamination,
    Policy,
    evaluate,
    next_state,
)
from kimoko.modules.publication.domain.checks import CheckOutcome, Severity
from kimoko.modules.publication.domain.inspection import Inspection
from kimoko.modules.publication.domain.request_state import RequestState
from kimoko.modules.publication.domain.rules import REGISTRY

CODES = ("integrity.hash", "security.formats", "hidden_metadata.strip")
PAGE = new_id()
PDF = Inspection("application/pdf")


def policies() -> list[Policy]:
    return [Policy(new_id(), code, 1, Severity.BLOCKING, False) for code in CODES]


def file(
    inspection: Inspection | None = PDF,
    *,
    outcome: str = "ok",
    media: str = "application/pdf",
    role: str = "block_file",
) -> FileExamination:
    return FileExamination(new_id(), media, role, outcome, inspection)


def run(examinations: tuple[PageExamination, ...] | None):
    context = CheckContext(
        request_id=new_id(),
        today=date(2026, 12, 22),
        license="CC-BY",
        page_ids=(PAGE,),
        blocks=(),
        examinations=examinations,
    )
    found: dict[str, list[tuple[CheckOutcome, dict]]] = {}
    for result in evaluate(policies(), context, REGISTRY):
        found.setdefault(result.policy.code, []).append(
            (result.finding.outcome, dict(result.finding.details))
        )
    return found


def page(*files: FileExamination, sealed: bool = True, examined: bool = True) -> PageExamination:
    return PageExamination(PAGE, examined=examined, sealed=sealed, files=files)


def test_without_a_store_the_three_rules_are_skipped_never_passed():
    found = run(None)
    for code in CODES:
        assert found[code] == [(CheckOutcome.SKIPPED, {"reason": "NOT_AVAILABLE"})]


def test_intact_clean_files_pass_the_three_rules():
    found = run((page(file(), file(Inspection("image/png"), media="image/png")),))
    for code in CODES:
        assert [o for o, _ in found[code]] == [CheckOutcome.PASSED], code


def test_a_hash_that_differs_a_missing_object_or_a_bad_manifest_fail():
    found = run((page(file(outcome="mismatch"), file(outcome="missing"), sealed=False),))
    assert [(o, d["reason"]) for o, d in found["integrity.hash"]] == [
        (CheckOutcome.FAILED, "MANIFEST_MISMATCH"),
        (CheckOutcome.FAILED, "MISMATCH"),
        (CheckOutcome.FAILED, "MISSING"),
    ]


def test_a_technical_failure_of_the_read_is_an_error_and_a_page_without_seal_too():
    found = run((page(file(None, outcome="error")), page(examined=False)))
    assert [o for o, _ in found["integrity.hash"]] == [CheckOutcome.ERROR, CheckOutcome.ERROR]
    for code in ("security.formats", "hidden_metadata.strip"):  # the page not read at all
        assert (CheckOutcome.ERROR, {"reason": "NOT_EXAMINED"}) in found[code]
    # a file that was not read is never taken for clean (INV-11)
    for code in ("security.formats", "hidden_metadata.strip"):
        assert (CheckOutcome.ERROR, {"reason": "NOT_INSPECTED"}) in found[code]


def test_active_content_fails_and_names_kinds_only():
    active = Inspection("application/pdf", active_content=("javascript", "launch"))
    found = run((page(file(active)),))
    assert found["security.formats"] == [
        (CheckOutcome.FAILED, {"reason": "ACTIVE_CONTENT", "kinds": ["javascript", "launch"]})
    ]


def test_a_type_that_is_not_allowed_or_that_lies_fails():
    found = run(
        (
            page(
                file(Inspection("application/zip"), media="application/pdf"),
                file(Inspection("image/png"), media="application/pdf"),
            ),
        )
    )
    assert [d["reason"] for _, d in found["security.formats"]] == [
        "TYPE_NOT_ALLOWED",
        "MEDIA_TYPE_MISMATCH",
    ]


def test_an_unreadable_pdf_is_uncertain_on_both_rules():
    found = run((page(file(Inspection("application/pdf", readable=False))),))
    assert [o for o, _ in found["security.formats"]] == [CheckOutcome.UNCERTAIN]
    assert [o for o, _ in found["hidden_metadata.strip"]] == [CheckOutcome.UNCERTAIN]


def test_hidden_metadata_is_uncertain_with_kinds_and_a_count_only():
    carrying = Inspection("image/jpeg", hidden_metadata={"exif": 3, "gps": 1})
    found = run((page(file(carrying, media="image/jpeg")),))
    assert found["hidden_metadata.strip"] == [
        (CheckOutcome.UNCERTAIN, {"kinds": ["exif", "gps"], "count": 4})
    ]


def test_the_pdf_blocks_attached_to_the_pdfa_of_a_page_are_its_content_not_hidden_metadata():
    attached = Inspection("application/pdf", hidden_metadata={"attachments": 2})
    found = run((page(file(attached, role="archival_rendition")),))
    assert [o for o, _ in found["hidden_metadata.strip"]] == [CheckOutcome.PASSED]
    other = run((page(file(attached)),))  # the same in a file of a block: reported
    assert [o for o, _ in other["hidden_metadata.strip"]] == [CheckOutcome.UNCERTAIN]


def test_an_audio_file_is_skipped_for_the_metadata_not_passed():
    audio = Inspection("audio/mpeg", inspectable=False)
    found = run((page(file(audio, media="audio/mpeg")),))
    assert found["hidden_metadata.strip"] == [(CheckOutcome.SKIPPED, {"reason": "NOT_AVAILABLE"})]
    assert found["security.formats"][0][0] is CheckOutcome.PASSED


def test_a_request_with_metadata_to_decide_is_correctable_never_ready():
    all_policies = policies()
    carrying = Inspection("image/jpeg", hidden_metadata={"exif": 1})
    context = CheckContext(
        request_id=new_id(),
        today=date(2026, 12, 22),
        license="CC-BY",
        page_ids=(PAGE,),
        blocks=(),
        examinations=(page(file(carrying, media="image/jpeg")),),
    )
    results = evaluate(all_policies, context, REGISTRY)
    assert next_state(results, all_policies) is RequestState.NEEDS_CORRECTION
