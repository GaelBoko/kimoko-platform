"""The framework of the checks and the rules that read the database only (E10.3a; INV-11, INV-12,
DB-17, DB-27)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

import pytest

from kimoko.core.ids import new_id
from kimoko.modules.publication.domain.checking import (
    BlockFact,
    CheckContext,
    ConsentFact,
    Finding,
    Policy,
    evaluate,
    next_state,
    overall_outcome,
)
from kimoko.modules.publication.domain.checks import CheckOutcome, Severity
from kimoko.modules.publication.domain.request_state import RequestState
from kimoko.modules.publication.domain.rules import REGISTRY

PAGE, OTHER = new_id(), new_id()


def policy(code: str, severity: Severity = Severity.BLOCKING, *, rejects: bool = False) -> Policy:
    return Policy(new_id(), code, 1, severity, rejects)


def block(sensitivity: str = "none", *, page: UUID = PAGE, unsourced: bool = False) -> BlockFact:
    return BlockFact(new_id(), page, sensitivity, unsourced)


def context(**changes: object) -> CheckContext:
    base: dict[str, object] = {
        "request_id": new_id(),
        "today": date(2026, 12, 22),
        "license": "CC-BY-NC-4.0",
        "page_ids": (PAGE,),
        "blocks": (),
    }
    return CheckContext(**(base | changes))  # type: ignore[arg-type]


def run(code: str, ctx: CheckContext) -> list[Finding]:
    return list(REGISTRY[code].run(ctx, policy(code)))


def consent(
    kind: str = "image_rights",
    *,
    block_id: UUID | None = None,
    scope: str = "archive_and_publish",
    proof: bool = False,
    valid: bool = True,
    page: UUID = PAGE,
) -> ConsentFact:
    return ConsentFact(page, block_id, kind, scope, proof, valid)


# --- The engine ---------------------------------------------------------------------------------


class _Raises:
    code = "x.raises"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> list[Finding]:
        raise RuntimeError("secret content: canarie")


class _Silent:
    code = "x.silent"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> list[Finding]:
        return []


def test_a_rule_that_does_not_exist_yet_is_skipped_never_passed():
    results = evaluate([policy("security.formats")], context(), REGISTRY)
    assert [r.finding.outcome for r in results] == [CheckOutcome.SKIPPED]
    assert results[0].finding.details == {"reason": "NOT_AVAILABLE"}


def test_a_rule_that_raises_is_an_error_and_keeps_no_cause():
    results = evaluate([policy("x.raises")], context(), {"x.raises": _Raises()})
    assert results[0].finding.outcome is CheckOutcome.ERROR
    assert "canarie" not in repr(results[0].finding)


def test_a_rule_that_finds_nothing_still_answers_passed():
    results = evaluate([policy("x.silent")], context(), {"x.silent": _Silent()})
    assert [r.finding.outcome for r in results] == [CheckOutcome.PASSED]


def test_a_campaign_is_ready_only_when_every_blocking_rule_passed():
    policies = [policy("identification.org_rights"), policy("consent.sacred", rejects=True)]
    results = evaluate(policies, context(), REGISTRY)
    assert overall_outcome(results, policies) is CheckOutcome.PASSED
    assert next_state(results, policies) is RequestState.READY


def test_a_blocking_rule_that_could_not_run_blocks_but_does_not_reject():
    policies = [policy("consent.sacred", rejects=True), policy("security.formats")]
    results = evaluate(policies, context(), REGISTRY)  # formats: skipped (E10.3c2)
    assert overall_outcome(results, policies) is CheckOutcome.SKIPPED
    assert next_state(results, policies) is RequestState.NEEDS_CORRECTION  # not terminal


def test_a_failed_rule_that_rejects_definitively_rejects():
    policies = [policy("consent.sacred", rejects=True)]
    results = evaluate(policies, context(forbidden_block_ids=(new_id(),)), REGISTRY)
    assert overall_outcome(results, policies) is CheckOutcome.FAILED
    assert next_state(results, policies) is RequestState.REJECTED


def test_a_warning_that_fails_or_is_skipped_does_not_block():
    policies = [
        policy("identification.org_rights"),
        policy("privacy.signatures", Severity.WARNING),
    ]
    results = evaluate(policies, context(), REGISTRY)
    assert [r.finding.outcome for r in results] == [CheckOutcome.PASSED, CheckOutcome.SKIPPED]
    assert next_state(results, policies) is RequestState.READY


# --- The rules ----------------------------------------------------------------------------------


def test_integrity_archived_names_each_page_and_block_that_is_not():
    page, loose = new_id(), new_id()
    findings = run(
        "integrity.archived", context(unarchived_page_ids=(page,), unarchived_block_ids=(loose,))
    )
    assert {(f.outcome, f.target.type, f.target.id) for f in findings} == {
        (CheckOutcome.FAILED, "page", page),
        (CheckOutcome.FAILED, "block", loose),
    }
    assert [f.outcome for f in run("integrity.archived", context())] == [CheckOutcome.PASSED]


def test_scope_exact_refuses_a_block_whose_page_is_not_covered():
    stray = block(page=OTHER)
    findings = run("scope.exact", context(blocks=(block(), stray)))
    assert [(f.outcome, f.target.id) for f in findings] == [(CheckOutcome.FAILED, stray.id)]


@pytest.mark.parametrize("licence", [None, "", "   "])
def test_org_rights_needs_a_licence(licence: str | None):
    findings = run("identification.org_rights", context(license=licence))
    assert [f.outcome for f in findings] == [CheckOutcome.FAILED]
    assert findings[0].details == {"missing": "license"}


def test_an_identifiable_person_needs_a_valid_consent_to_publish():
    person = block("identifiable_person")
    ok = block("none")

    def outcomes(*consents: ConsentFact) -> list[CheckOutcome]:
        return [
            f.outcome
            for f in run("consent.required", context(blocks=(person, ok), consents=consents))
        ]

    assert outcomes() == [CheckOutcome.FAILED]
    assert outcomes(consent(scope="archive_only")) == [CheckOutcome.FAILED]
    assert outcomes(consent(valid=False)) == [CheckOutcome.FAILED]  # revoked or expired
    assert outcomes(consent(page=OTHER)) == [CheckOutcome.FAILED]
    assert outcomes(consent(block_id=new_id())) == [CheckOutcome.FAILED]  # another block's
    assert outcomes(consent()) == [CheckOutcome.PASSED]  # of the page
    assert outcomes(consent(block_id=person.id)) == [CheckOutcome.PASSED]  # of the block
    assert outcomes(consent("community_fpic", proof=True)) == [CheckOutcome.FAILED]


def test_community_knowledge_needs_a_free_prior_informed_consent_with_its_proof():
    shared = block("community_knowledge")

    def outcome(*consents: ConsentFact) -> CheckOutcome:
        return run("consent.required", context(blocks=(shared,), consents=consents))[0].outcome

    assert outcome(consent("image_rights")) is CheckOutcome.FAILED
    assert outcome(consent("community_fpic", proof=False)) is CheckOutcome.FAILED
    assert outcome(consent("community_fpic", proof=True, valid=False)) is CheckOutcome.FAILED
    assert outcome(consent("community_fpic", proof=True)) is CheckOutcome.PASSED


def test_sacred_and_restricted_blocks_are_never_publishable():
    forbidden = new_id()
    assert [f.outcome for f in run("consent.sacred", context())] == [CheckOutcome.PASSED]
    findings = run("consent.sacred", context(forbidden_block_ids=(forbidden,)))
    assert [(f.outcome, f.target.id) for f in findings] == [(CheckOutcome.FAILED, forbidden)]
    reached = block("sacred")  # INV-12: a second line of defence behind the resolution
    assert run("consent.sacred", context(blocks=(reached,)))[0].outcome is CheckOutcome.FAILED


def test_unsourced_blocks_are_counted_not_blocked():
    findings = run(
        "sources.unsourced", context(blocks=(block(unsourced=True), block(), block(unsourced=True)))
    )
    assert [(f.outcome, f.details) for f in findings] == [
        (CheckOutcome.PASSED, {"unsourced_blocks": 2})
    ]


def test_signatures_are_not_checked_before_phase_2():
    findings = run("privacy.signatures", context())
    assert [(f.outcome, f.details) for f in findings] == [
        (CheckOutcome.SKIPPED, {"reason": "PHASE_2"})
    ]


def test_no_finding_carries_anything_but_counts_and_codes():
    ctx = context(
        blocks=(block("identifiable_person"), block(unsourced=True)),
        unarchived_page_ids=(new_id(),),
        forbidden_block_ids=(new_id(),),
    )
    for check in REGISTRY.values():
        for finding in check.run(ctx, policy(check.code)):
            assert all(isinstance(v, str | int | bool) for v in finding.details.values())


# --- The rules on the files and the texts (E10.3c1) -----------------------------------------------


def test_personal_data_is_recognised_without_keeping_the_text():
    from kimoko.modules.publication.domain.pii import detect

    kinds = {d.entity_type: d for d in detect("a@b.org, FR76 3000 6000 0112 3456 7890 189")}
    assert set(kinds) == {"EMAIL_ADDRESS", "IBAN_CODE"}
    assert detect("En 1952, le 12 mars, 3 000 personnes et FR00 1234 5678 9012 3456 7890") == []
    [phone] = detect("Appelez le 06 12 34 56 78")
    assert (phone.entity_type, phone.confidence < 0.85) == ("PHONE_NUMBER", True)


def test_antivirus_passes_clean_files_fails_infected_and_doubts_unscanned():
    from kimoko.modules.publication.domain.checking import FileFact

    files = tuple(FileFact(new_id(), "image/png", s) for s in ("clean", "infected", "pending"))
    outcomes = [
        (f.outcome, f.details["reason"]) for f in run("security.antivirus", context(files=files))
    ]
    assert outcomes == [(CheckOutcome.FAILED, "INFECTED"), (CheckOutcome.UNCERTAIN, "NOT_SCANNED")]
    assert [f.outcome for f in run("security.antivirus", context(files=files[:1]))] == [
        CheckOutcome.PASSED
    ]


def test_pii_fails_on_a_certain_detection_and_doubts_a_likely_one():
    from kimoko.modules.publication.domain.checking import TextFact

    texts = (
        TextFact(new_id(), "ecrire a canarie10@x.org"),
        TextFact(new_id(), "tel 06 12 34 56 78"),
    )
    found = run("privacy.pii", context(texts=texts))
    assert [f.outcome for f in found] == [CheckOutcome.FAILED, CheckOutcome.UNCERTAIN]
    assert "canarie10" not in repr([dict(f.details) for f in found])  # DB-17
    assert [f.outcome for f in run("privacy.pii", context())] == [CheckOutcome.PASSED]


def test_legibility_flags_an_empty_page_and_a_poor_recognition():
    from kimoko.modules.publication.domain.checking import PageQualityFact

    pages = (
        PageQualityFact(new_id(), 0, None),
        PageQualityFact(new_id(), 2, 0.2),
        PageQualityFact(new_id(), 2, 0.9),
    )
    found = run("quality.legibility", context(page_qualities=pages))
    assert [(f.outcome, f.details["reason"]) for f in found] == [
        (CheckOutcome.FAILED, "EMPTY_PAGE"),
        (CheckOutcome.FAILED, "LOW_QUALITY"),
    ]
