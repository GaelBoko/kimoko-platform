# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""A campaign of checks against a real PostgreSQL (E10.3a; INV-3, INV-6, INV-11, INV-12, DB-17,
DB-27).

The campaign is driven directly, in a transaction with the rights of Ben, the author: `authorize`
and the task that runs it come with E10.3b. Pages are archived by SQL, as in the service tests.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any
from uuid import UUID

import pytest

from kimoko.core.audit import AuditActor
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.ids import new_id
from kimoko.modules.archiving.api import ExaminedFile, ExaminedPage
from kimoko.modules.publication.api import (
    CampaignOutcome,
    RequestOptions,
    RequestState,
    run_campaign,
)
from kimoko.modules.publication.domain.inspection import Inspection
from kimoko.modules.publication.services.campaigns import PageExaminer
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    CANARY,
    WHOLE,
    World,
    _page_item,
    world,
)

pytestmark = pytest.mark.docker

OPTIONS = RequestOptions(public_title="Mouyondzi", license="CC-BY-NC-4.0")
IMPLEMENTED = {
    "integrity.archived",
    "scope.exact",
    "identification.org_rights",
    "consent.required",
    "consent.sacred",
    "sources.unsourced",
    "security.antivirus",
    "privacy.pii",
    "quality.legibility",
}


async def _campaign(
    world: World, options: RequestOptions = OPTIONS, examiner: PageExaminer | None = None
) -> CampaignOutcome:
    policy = world.policy()
    created = await world.service.create(policy, world.document, scope=[WHOLE], options=options)
    return await _again(world, created.request.id, examiner)


async def _again(
    world: World, request_id: UUID, examiner: PageExaminer | None = None
) -> CampaignOutcome:
    policy = world.policy()
    view = await world.service.get(policy, request_id)
    async with UnitOfWork(world.sessions, policy.context.db_scope()) as uow:
        return await run_campaign(
            uow, AuditActor.of(policy.context), view.request, view.scope, examiner=examiner
        )


class _Examiner:
    """What the seal verification answers for the pages of the scope, as it is told to."""

    def __init__(self, *files: tuple[str, str, Inspection | None], sealed: bool = True) -> None:
        self._files, self._sealed = files, sealed

    async def examine(
        self, uow: UnitOfWork, organization_id: UUID, page_id: UUID, inspect: Any
    ) -> ExaminedPage[Inspection] | None:
        return ExaminedPage(
            page_id,
            self._sealed,
            tuple(
                ExaminedFile(new_id(), "application/pdf", "archival_rendition", outcome, found)
                for outcome, _, found in self._files
            ),
        )


def _by_code(outcome: CampaignOutcome) -> dict[str, list[Any]]:
    found: dict[str, list[Any]] = {}
    for result in outcome.results:
        found.setdefault(result.policy.code, []).append(result.finding)
    return found


async def test_a_campaign_answers_every_active_rule_and_blocks_on_the_ones_not_written_yet(
    world: World,
):
    await world.page(_text("un"), _text(CANARY))

    outcome = await _campaign(world)

    codes = _by_code(outcome)
    assert "consent.living_person_sheet" not in codes  # inactive until phase 2 (DB-27)
    assert len(codes) == 13
    for code, findings in codes.items():
        if code in IMPLEMENTED:
            assert [f.outcome.value for f in findings] == ["passed"], code
        else:
            assert [f.outcome.value for f in findings] == ["skipped"], code  # never a success
    assert codes["sources.unsourced"][0].details == {"unsourced_blocks": 2}
    assert outcome.overall.value == "skipped"
    assert outcome.next_state is RequestState.NEEDS_CORRECTION  # INV-11: the tools come in E10.3c

    runs = await world.sql(
        "SELECT finished_at IS NOT NULL, overall_outcome::text, engine_version"
        " FROM app.publication_check_run WHERE id = $1",
        outcome.run_id,
    )
    assert [tuple(r) for r in runs] == [(True, "skipped", "1.0.0")]
    stored = await world.sql(
        "SELECT policy_code, policy_version, severity::text, target_type"
        " FROM app.publication_check_result WHERE run_id = $1",
        outcome.run_id,
    )
    assert len(stored) == len(outcome.results)
    assert all(row[1] == 1 for row in stored)


async def test_the_journal_and_the_results_hold_no_content(world: World):
    await world.page(_text(CANARY))
    outcome = await _campaign(world)
    request_id = (await world.sql("SELECT id FROM app.publication_request"))[0][0]

    journal = await world.sql(
        "SELECT operation, details::text FROM app.audit_log WHERE object_id = $1 ORDER BY seq",
        request_id,
    )
    assert [row[0] for row in journal] == ["PUBLICATION_REQUESTED", "PUBLICATION_CHECKED"]
    assert str(outcome.run_id) in journal[-1][1]
    for table in ("publication_check_result", "publication_check_run", "audit_log"):
        rows = await world.sql(f"SELECT t::text FROM app.{table} t")  # noqa: S608
        assert all(CANARY not in row[0] for row in rows), table


async def test_without_a_licence_the_rights_rule_fails_with_a_reason_and_no_text(world: World):
    await world.page(_text("un"))
    outcome = await _campaign(world, replace(OPTIONS, license=None))
    [finding] = _by_code(outcome)["identification.org_rights"]
    assert (finding.outcome.value, dict(finding.details)) == ("failed", {"missing": "license"})
    assert outcome.overall.value == "failed"


async def test_an_identifiable_person_blocks_until_a_valid_consent_is_given(world: World):
    _, (person, _other) = await world.page(
        _text("portrait", sensitivity="identifiable_person"), _text("autre")
    )
    page = (await world.sql("SELECT page_id FROM app.block WHERE id = $1", person))[0][0]

    first = await _campaign(world)
    [failed] = _by_code(first)["consent.required"]
    assert (failed.outcome.value, failed.target.id) == ("failed", person)

    await world.sql(
        "INSERT INTO app.consent (id, organization_id, page_id, block_id, subject_kind,"
        " subject_label_enc, consent_type, scope, declared_by)"
        " VALUES ($1, $2, $3, $4, 'person', '\\x01', 'image_rights', 'archive_only', $5)",
        new_id(), ORG_B, page, person, world.people["sub-ben"],
    )  # fmt: skip
    assert _by_code(await _campaign(world))["consent.required"][0].outcome.value == "failed"

    await world.sql(
        "INSERT INTO app.consent (id, organization_id, page_id, block_id, subject_kind,"
        " subject_label_enc, consent_type, scope, declared_by)"
        " VALUES ($1, $2, $3, $4, 'person', '\\x01', 'image_rights', 'archive_and_publish', $5)",
        new_id(), ORG_B, page, person, world.people["sub-ben"],
    )  # fmt: skip
    assert _by_code(await _campaign(world))["consent.required"][0].outcome.value == "passed"


async def test_a_revoked_consent_does_not_count(world: World):
    _, (person,) = await world.page(_text("portrait", sensitivity="identifiable_person"))
    page = (await world.sql("SELECT page_id FROM app.block WHERE id = $1", person))[0][0]
    consent = new_id()
    await world.sql(
        "INSERT INTO app.consent (id, organization_id, page_id, block_id, subject_kind,"
        " subject_label_enc, consent_type, scope, declared_by)"
        " VALUES ($1, $2, $3, $4, 'person', '\\x01', 'image_rights', 'archive_and_publish', $5)",
        consent, ORG_B, page, person, world.people["sub-ben"],
    )  # fmt: skip
    assert _by_code(await _campaign(world))["consent.required"][0].outcome.value == "passed"
    await world.sql(
        "UPDATE app.consent SET revoked_at = now(), revoked_by = $2 WHERE id = $1",
        consent, world.people["sub-ben"],
    )  # fmt: skip
    assert _by_code(await _campaign(world))["consent.required"][0].outcome.value == "failed"


async def test_a_page_withdrawn_since_the_request_is_reported_not_raised(world: World):
    keep, _ = await world.page(_text("un"))
    gone, _ = await world.page(_text("deux"))
    created = await world.service.create(
        world.policy(), world.document, scope=[WHOLE, _page_item(gone)], options=OPTIONS
    )
    await world.sql("UPDATE app.page SET state = 'withdrawn' WHERE id = $1", gone)

    outcome = await _again(world, created.request.id)

    [finding] = _by_code(outcome)["integrity.archived"]
    assert (finding.outcome.value, finding.target.type, finding.target.id) == (
        "failed",
        "page",
        gone,
    )
    assert keep != gone
    assert outcome.next_state is RequestState.NEEDS_CORRECTION


async def test_a_second_campaign_adds_a_run_and_never_touches_the_first(world: World):
    await world.page(_text("un"))
    first = await _campaign(world)
    request_id = (await world.sql("SELECT id FROM app.publication_request"))[0][0]
    second = await _again(world, request_id)
    assert first.run_id != second.run_id
    runs = await world.sql(
        "SELECT id FROM app.publication_check_run WHERE request_id = $1 ORDER BY started_at",
        request_id,
    )
    assert [r[0] for r in runs] == [first.run_id, second.run_id]
    count = await world.sql(
        "SELECT count(*) FROM app.publication_check_result WHERE run_id = $1", first.run_id
    )
    assert count[0][0] == len(first.results)


async def _insert_text(world: World, block: UUID, plain: str, quality: float | None) -> None:
    page = (await world.sql("SELECT page_id FROM app.block WHERE id = $1", block))[0][0]
    await world.sql(
        "INSERT INTO app.page_text (id, organization_id, page_id, block_id, engine,"
        " engine_version, plain_text, quality_score) VALUES ($1, $2, $3, $4, 'tesseract', '5',"
        " $5, $6)",
        new_id(), ORG_B, page, block, plain, quality,
    )  # fmt: skip


async def test_an_infected_file_fails_the_antivirus_and_rejects_for_good(world: World):
    world.rendition_scan = "infected"
    await world.page(_text("un"))
    outcome = await _campaign(world)
    [finding] = _by_code(outcome)["security.antivirus"]
    assert (finding.outcome.value, dict(finding.details)) == ("failed", {"reason": "INFECTED"})
    assert outcome.next_state is RequestState.REJECTED


async def test_a_file_not_scanned_yet_is_uncertain_and_never_a_success(world: World):
    world.rendition_scan = "pending"
    await world.page(_text("un"))
    outcome = await _campaign(world)
    [finding] = _by_code(outcome)["security.antivirus"]
    assert (finding.outcome.value, dict(finding.details)) == (
        "uncertain",
        {"reason": "NOT_SCANNED"},
    )
    assert outcome.next_state is RequestState.NEEDS_CORRECTION


async def test_personal_data_in_a_block_is_found_in_the_typed_and_the_recognised_text(world: World):
    _, (typed, scanned) = await world.page(_text(f"ecrire a {CANARY}@example.org"), _text("scan"))
    await _insert_text(world, scanned, "appelez le 06 12 34 56 78", 0.9)

    outcome = await _campaign(world)

    found = {f.target.id: f for f in _by_code(outcome)["privacy.pii"]}
    assert found[typed].outcome.value == "failed"
    assert dict(found[typed].details)["entity_types"] == ["EMAIL_ADDRESS"]
    assert found[scanned].outcome.value == "uncertain"
    for table in ("publication_check_result", "audit_log"):  # DB-17: the text found is never kept
        rows = await world.sql(f"SELECT t::text FROM app.{table} t")  # noqa: S608
        assert all(CANARY not in row[0] and "06 12" not in row[0] for row in rows), table


async def test_a_poor_recognition_is_a_warning_on_the_page(world: World):
    page, (block,) = await world.page(_text("scan"))
    await _insert_text(world, block, "t0rn t3xt", 0.2)

    outcome = await _campaign(world)

    [finding] = _by_code(outcome)["quality.legibility"]
    assert finding.outcome.value == "failed"
    assert dict(finding.details) == {"reason": "LOW_QUALITY", "score": 0.2}
    assert finding.target.id == page


CLEAN = Inspection("application/pdf")
FILE_RULES = ("integrity.hash", "security.formats", "hidden_metadata.strip")


async def test_the_rules_on_files_run_with_the_seal_verification_and_pass_on_clean_files(
    world: World,
):
    await world.page(_text("un"))

    outcome = await _campaign(world, examiner=_Examiner(("ok", "", CLEAN)))

    codes = _by_code(outcome)
    for code in FILE_RULES:
        assert [f.outcome.value for f in codes[code]] == ["passed"], code
    assert [f.outcome.value for f in codes["privacy.signatures"]] == ["skipped"]  # phase 2


async def test_an_altered_file_a_bad_manifest_or_active_content_keep_the_request_from_being_ready(
    world: World,
):
    await world.page(_text("un"))
    active = Inspection("application/pdf", active_content=("javascript",))
    cases = [
        (_Examiner(("mismatch", "", None)), "integrity.hash", "failed"),
        (_Examiner(("ok", "", CLEAN), sealed=False), "integrity.hash", "failed"),
        (_Examiner(("ok", "", active)), "security.formats", "failed"),
        (_Examiner(("ok", "", None)), "security.formats", "error"),
    ]
    for examiner, code, expected in cases:
        outcome = await _campaign(world, examiner=examiner)
        assert {f.outcome.value for f in _by_code(outcome)[code]} == {expected}, code
        assert outcome.next_state is not RequestState.READY  # INV-11


async def test_hidden_metadata_is_uncertain_and_its_details_hold_kinds_and_counts_only(
    world: World,
):
    await world.page(_text(CANARY))
    carrying = Inspection("application/pdf", hidden_metadata={"properties": 1})

    outcome = await _campaign(world, examiner=_Examiner(("ok", "", carrying)))

    (finding,) = _by_code(outcome)["hidden_metadata.strip"]
    assert finding.outcome.value == "uncertain"
    assert dict(finding.details) == {"kinds": ["properties"], "count": 1}
    stored = await world.sql(
        "SELECT details::text FROM app.publication_check_result WHERE run_id = $1", outcome.run_id
    )
    assert CANARY not in str(stored)


async def test_a_page_that_cannot_be_examined_is_an_error_and_the_campaign_still_ends(
    world: World,
):
    await world.page(_text("un"))

    class _Broken:
        async def examine(self, *args: Any) -> ExaminedPage[Inspection] | None:
            raise KimokoError(ErrorCode.INTERNAL_ERROR)  # archived, but no seal to read

    outcome = await _campaign(world, examiner=_Broken())

    assert [f.outcome.value for f in _by_code(outcome)["integrity.hash"]] == ["error"]
    assert outcome.next_state is RequestState.NEEDS_CORRECTION
