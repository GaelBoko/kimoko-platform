"""The rules of phase 1 that read the database only (E10.3a; DOMAIN_MODEL.md §9.12). Pure.

E10.3c1 adds `security.antivirus`, `privacy.pii` and `quality.legibility`. Not here yet, so
`skipped` until they come (INV-11, DB-27): `integrity.hash`, `security.formats` and
`hidden_metadata.strip` (E10.3c2, they read the decrypted files). `consent.living_person_sheet`
is inactive until phase 2.
`scope.exact` checks here the scope as resolved; the comparison with the generated copy is the
publisher's (E11).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final

from kimoko.modules.publication.domain.checking import (
    BlockFact,
    CheckContext,
    ConsentFact,
    Finding,
    Policy,
    PublicationCheck,
    Target,
)
from kimoko.modules.publication.domain.checks import CheckOutcome
from kimoko.modules.publication.domain.pii import HIGH_CONFIDENCE, detect

__all__ = ["REGISTRY"]

_PASSED: Final = Finding(CheckOutcome.PASSED)
_PUBLISHABLE: Final = "archive_and_publish"
_MIN_QUALITY: Final = 0.5  # of the mean confidence of the recognition; a policy can set it


def _failed(
    target_type: str, ids: Sequence[object], details: Mapping[str, str | int]
) -> list[Finding]:
    return [Finding(CheckOutcome.FAILED, Target(target_type, i), details) for i in ids]  # type: ignore[arg-type]


class IntegrityArchived:
    code = "integrity.archived"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        findings = _failed("page", context.unarchived_page_ids, {"reason": "NOT_ARCHIVED"})
        findings += _failed("block", context.unarchived_block_ids, {"reason": "NOT_ARCHIVED"})
        return findings or [_PASSED]


class ScopeExact:
    code = "scope.exact"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        covered = set(context.page_ids)
        stray = [b.id for b in context.blocks if b.page_id not in covered]
        return _failed("block", stray, {"reason": "OUTSIDE_SCOPE"}) or [_PASSED]


class OrgRights:
    code = "identification.org_rights"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        if context.license is None or not context.license.strip():
            return [Finding(CheckOutcome.FAILED, details={"missing": "license"})]
        return [_PASSED]


def _covers(consent: ConsentFact, block: BlockFact, *, community: bool) -> bool:
    base = (
        consent.valid
        and consent.scope == _PUBLISHABLE
        and consent.page_id == block.page_id
        and consent.block_id in (None, block.id)  # a consent of the page covers its blocks
    )
    if community:
        return base and consent.consent_type == "community_fpic" and consent.has_proof
    return base and consent.consent_type != "community_fpic"


class ConsentRequired:
    """A block about an identifiable person needs a valid consent to publish; community knowledge
    needs a free, prior and informed one with its proof (H-11)."""

    code = "consent.required"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        findings: list[Finding] = []
        for block in context.blocks:
            if block.sensitivity not in ("identifiable_person", "community_knowledge"):
                continue
            community = block.sensitivity == "community_knowledge"
            if not any(_covers(c, block, community=community) for c in context.consents):
                findings.append(
                    Finding(
                        CheckOutcome.FAILED,
                        Target("block", block.id),
                        {"sensitivity": block.sensitivity, "reason": "NO_VALID_CONSENT"},
                    )
                )
        return findings or [_PASSED]


class ConsentSacred:
    code = "consent.sacred"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        never = {"sacred", "restricted"}
        found = list(context.forbidden_block_ids) + [
            b.id for b in context.blocks if b.sensitivity in never
        ]
        return _failed("block", found, {"reason": "NOT_PUBLISHABLE"}) or [_PASSED]


class SourcesUnsourced:
    """Information only: the blocks without a source will show « Non sourcé » (INV-8)."""

    code = "sources.unsourced"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        count = sum(1 for b in context.blocks if b.unsourced)
        return [Finding(CheckOutcome.PASSED, details={"unsourced_blocks": count})]


_SCAN_PENDING: Final = frozenset({"pending", "scanning"})


class Antivirus:
    """The files of the publication were scanned when they came in (ClamAV, E3). A file that is
    not `clean` is never published: an infected one rejects for good (policy), one not scanned yet
    is `uncertain`."""

    code = "security.antivirus"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        findings: list[Finding] = []
        for file in context.files:
            if file.scan_state == "clean":
                continue
            pending = file.scan_state in _SCAN_PENDING
            findings.append(
                Finding(
                    CheckOutcome.UNCERTAIN if pending else CheckOutcome.FAILED,
                    Target("file", file.id),
                    {"reason": "NOT_SCANNED" if pending else file.scan_state.upper()},
                )
            )
        return findings or [_PASSED]


class PersonalData:
    """E-mail addresses, IBANs and telephone numbers in the text of the kept blocks. High
    confidence is `failed`, lower is `uncertain` until a person decides (E10.4)."""

    code = "privacy.pii"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        threshold = policy.parameters.get("high_confidence", HIGH_CONFIDENCE)
        high_confidence = (
            float(threshold) if isinstance(threshold, int | float) else HIGH_CONFIDENCE
        )
        findings: list[Finding] = []
        for fact in context.texts:
            detections = detect(fact.text)
            if not detections:
                continue
            best = max(d.confidence for d in detections)
            findings.append(
                Finding(
                    CheckOutcome.FAILED if best >= high_confidence else CheckOutcome.UNCERTAIN,
                    Target("block", fact.block_id),
                    {
                        "entity_types": sorted(d.entity_type for d in detections),
                        "confidence": best,
                        "count": sum(d.count for d in detections),
                    },
                )
            )
        return findings or [_PASSED]


class Legibility:
    """An empty page, or a recognised text below the quality the policy asks for. A warning: it
    tells the author, it does not block."""

    code = "quality.legibility"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        raw = policy.parameters.get("min_quality_score", _MIN_QUALITY)
        minimum = float(raw) if isinstance(raw, int | float) else _MIN_QUALITY
        findings: list[Finding] = []
        for page in context.page_qualities:
            if page.block_count == 0:
                findings.append(
                    Finding(
                        CheckOutcome.FAILED, Target("page", page.page_id), {"reason": "EMPTY_PAGE"}
                    )
                )
            elif page.min_quality is not None and page.min_quality < minimum:
                findings.append(
                    Finding(
                        CheckOutcome.FAILED,
                        Target("page", page.page_id),
                        {"reason": "LOW_QUALITY", "score": round(page.min_quality, 3)},
                    )
                )
        return findings or [_PASSED]


class SignaturesPhase2:
    code = "privacy.signatures"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        return [Finding(CheckOutcome.SKIPPED, details={"reason": "PHASE_2"})]


REGISTRY: Final[Mapping[str, PublicationCheck]] = {
    check.code: check
    for check in (
        IntegrityArchived(),
        ScopeExact(),
        OrgRights(),
        ConsentRequired(),
        ConsentSacred(),
        SourcesUnsourced(),
        Antivirus(),
        PersonalData(),
        Legibility(),
        SignaturesPhase2(),
    )
}
