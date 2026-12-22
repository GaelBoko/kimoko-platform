"""The rules of phase 1 that read the database only (E10.3a; DOMAIN_MODEL.md §9.12). Pure.

Not here yet, so `skipped` until they come (INV-11, DB-27): `integrity.hash`, `security.antivirus`,
`security.formats`, `privacy.pii`, `hidden_metadata.strip` and `quality.legibility` (E10.3c, they
need tools or the recognised text). `consent.living_person_sheet` is inactive until phase 2.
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

__all__ = ["REGISTRY"]

_PASSED: Final = Finding(CheckOutcome.PASSED)
_PUBLISHABLE: Final = "archive_and_publish"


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
        SignaturesPhase2(),
    )
}
