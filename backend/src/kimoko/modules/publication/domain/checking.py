"""Framework of the checks of a publication (E10.3a; DOMAIN_MODEL.md §9.12, DB-17, DB-27; INV-11).
Pure.

A rule is a `PublicationCheck`: a `code`, a `version` and `run(context)`, which answers findings
about targets (the request, a page, a block). The registry maps a code to its rule; the policies
of the database say which codes are active, their severity and whether they reject for good.

- An active policy whose rule does not exist yet (the tools of E10.3c, a phase 2 rule) is not
  silently passed: its finding is `skipped`, which is never a success (INV-11, DB-27). A blocking
  rule that is `skipped` keeps the request from being ready.
- A rule that raises gives an `error` finding, whose details name no cause: nothing of the content
  or of the exception leaves the engine (DB-17).
- A rule that finds nothing wrong still answers: one `passed` finding on the request, so that the
  campaign has a result for every active rule (`is_ready` asks for it).

`details` carries counts and codes, never a snippet of the content (DB-17).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Final, Protocol
from uuid import UUID

from kimoko.modules.publication.domain.checks import (
    CheckOutcome,
    CheckResult,
    Severity,
    is_ready,
    is_rejected,
)
from kimoko.modules.publication.domain.inspection import Inspection
from kimoko.modules.publication.domain.request_state import RequestState

__all__ = [
    "ENGINE_VERSION",
    "BlockFact",
    "CheckContext",
    "ConsentFact",
    "EvaluatedResult",
    "FileExamination",
    "FileFact",
    "Finding",
    "PageExamination",
    "PageQualityFact",
    "Policy",
    "PublicationCheck",
    "Target",
    "TextFact",
    "evaluate",
    "next_state",
    "overall_outcome",
]

ENGINE_VERSION: Final = "1.0.0"

Details = Mapping[str, str | int | float | bool | list[str]]


@dataclass(frozen=True, slots=True)
class Target:
    type: str  # `request` | `page` | `block` | `file`
    id: UUID | None = None


REQUEST_TARGET: Final = Target("request")


@dataclass(frozen=True, slots=True)
class Finding:
    outcome: CheckOutcome
    target: Target = REQUEST_TARGET
    details: Details = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class BlockFact:
    id: UUID
    page_id: UUID
    sensitivity: str
    unsourced: bool


@dataclass(frozen=True, slots=True)
class ConsentFact:
    """A consent of a page (`block_id` is None) or of a block, without who it is about."""

    page_id: UUID
    block_id: UUID | None
    consent_type: str
    scope: str
    has_proof: bool
    valid: bool  # not revoked, not expired, today


@dataclass(frozen=True, slots=True)
class FileFact:
    """A file the publication would carry: of a block, or the PDF/A of a page."""

    id: UUID
    media_type: str
    scan_state: str  # `file_object.scan_state`


@dataclass(frozen=True, slots=True)
class FileExamination:
    """A file of an archived page, hashed again and read (E10.3c2). `inspection` is `None` when the
    file was not intact, too large or unreadable by the inspector: it was not examined."""

    file_id: UUID
    media_type: str  # as recorded
    role: str  # `archival_rendition` or `block_file`
    outcome: str  # fixity: `ok`, `mismatch`, `missing`, `unreadable`, `error`
    inspection: Inspection | None


@dataclass(frozen=True, slots=True)
class PageExamination:
    page_id: UUID
    examined: bool  # False: the page has no seal to compare with
    sealed: bool  # the manifest is intact and says what the database holds
    files: tuple[FileExamination, ...] = ()


@dataclass(frozen=True, slots=True)
class TextFact:
    """The text of a kept block, for the checks only: it is never stored or logged (DB-17)."""

    block_id: UUID
    text: str


@dataclass(frozen=True, slots=True)
class PageQualityFact:
    page_id: UUID
    block_count: int
    min_quality: float | None  # of the recognised text of its blocks; None if none measured


@dataclass(frozen=True, slots=True)
class CheckContext:
    """What the rules read: the scope as it resolves today and the facts about it."""

    request_id: UUID
    today: date
    license: str | None
    page_ids: tuple[UUID, ...]  # covered archived pages
    blocks: tuple[BlockFact, ...]  # kept blocks of those pages
    unarchived_page_ids: tuple[UUID, ...] = ()  # named by the scope, not archived (INV-3)
    unarchived_block_ids: tuple[UUID, ...] = ()
    forbidden_block_ids: tuple[UUID, ...] = ()  # `sacred` or `restricted`, named (INV-12)
    consents: tuple[ConsentFact, ...] = ()
    files: tuple[FileFact, ...] = ()
    texts: tuple[TextFact, ...] = ()
    page_qualities: tuple[PageQualityFact, ...] = ()
    # `None`: the worker has no store or keys, so the rules on files cannot run (INV-11, DB-27)
    examinations: tuple[PageExamination, ...] | None = None


@dataclass(frozen=True, slots=True)
class Policy:
    id: UUID
    code: str
    version: int
    severity: Severity
    rejects_definitively: bool
    parameters: Mapping[str, object] = field(default_factory=dict)


class PublicationCheck(Protocol):
    code: str
    version: int

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]: ...


@dataclass(frozen=True, slots=True)
class EvaluatedResult:
    policy: Policy
    finding: Finding

    def as_check_result(self) -> CheckResult:
        return CheckResult(
            policy_code=self.policy.code,
            outcome=self.finding.outcome,
            severity=self.policy.severity,
            rejects_definitively=self.policy.rejects_definitively,
        )


def evaluate(
    policies: Iterable[Policy],
    context: CheckContext,
    registry: Mapping[str, PublicationCheck],
) -> list[EvaluatedResult]:
    """Every policy in the order given, one or more findings each."""
    results: list[EvaluatedResult] = []
    for policy in policies:
        check = registry.get(policy.code)
        if check is None:
            findings: Sequence[Finding] = [
                Finding(CheckOutcome.SKIPPED, details={"reason": "NOT_AVAILABLE"})
            ]
        else:
            try:
                findings = check.run(context, policy) or [Finding(CheckOutcome.PASSED)]
            except Exception:
                findings = [Finding(CheckOutcome.ERROR, details={"reason": "RULE_ERROR"})]
        results.extend(EvaluatedResult(policy, finding) for finding in findings)
    return results


_WORST: Final = (
    CheckOutcome.FAILED,
    CheckOutcome.ERROR,
    CheckOutcome.UNCERTAIN,
    CheckOutcome.SKIPPED,
)


def overall_outcome(results: Sequence[EvaluatedResult], policies: Sequence[Policy]) -> CheckOutcome:
    """`passed` when the campaign is ready, else the worst outcome of a blocking rule."""
    checks = [r.as_check_result() for r in results]
    if is_ready(checks, _blocking_codes(policies)):
        return CheckOutcome.PASSED
    blocking = {r.finding.outcome for r in results if r.policy.severity is Severity.BLOCKING}
    for outcome in _WORST:
        if outcome in blocking:
            return outcome
    return CheckOutcome.SKIPPED  # a blocking rule without any result: incomplete


def next_state(results: Sequence[EvaluatedResult], policies: Sequence[Policy]) -> RequestState:
    """`checking -> rejected | ready | needs_correction` (DOM-07)."""
    checks = [r.as_check_result() for r in results]
    # A request is rejected for good only on a `failed` rule that rejects (a sacred block, a virus):
    # a rule that could not run (`skipped`, `error`) or doubts (`uncertain`) leaves it correctable,
    # since `is_rejected` reads "not passed".
    if is_rejected(c for c in checks if c.outcome is CheckOutcome.FAILED):
        return RequestState.REJECTED
    if is_ready(checks, _blocking_codes(policies)):
        return RequestState.READY
    return RequestState.NEEDS_CORRECTION


def _blocking_codes(policies: Iterable[Policy]) -> set[str]:
    return {p.code for p in policies if p.severity is Severity.BLOCKING}
