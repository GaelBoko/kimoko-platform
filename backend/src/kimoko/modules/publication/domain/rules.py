"""The rules of phase 1 that read the database only (E10.3a; DOMAIN_MODEL.md §9.12). Pure.

E10.3c1 adds `security.antivirus`, `privacy.pii` and `quality.legibility`; E10.3c2 adds
`integrity.hash`, `security.formats` and `hidden_metadata.strip`, which read the decrypted files
(`examinations`; without them they are `skipped`, never passed: INV-11, DB-27).
`consent.living_person_sheet` is inactive until phase 2.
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
    FileExamination,
    Finding,
    Policy,
    PublicationCheck,
    Target,
)
from kimoko.modules.publication.domain.checks import CheckOutcome
from kimoko.modules.publication.domain.inspection import ALLOWED_MEDIA_TYPES, Inspection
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


_NOT_AVAILABLE: Final = Finding(CheckOutcome.SKIPPED, details={"reason": "NOT_AVAILABLE"})
_NOT_READ: Final = {"reason": "NOT_INSPECTED"}


class IntegrityHash:
    """The files of the pages hashed again equal what was recorded, and the manifest says what the
    database holds (the seal check of E5.8, read only)."""

    code = "integrity.hash"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        if context.examinations is None:
            return [_NOT_AVAILABLE]
        findings: list[Finding] = []
        for page in context.examinations:
            if not page.examined:
                findings.append(
                    Finding(
                        CheckOutcome.ERROR, Target("page", page.page_id), {"reason": "NOT_SEALED"}
                    )
                )
                continue
            if not page.sealed:
                findings.append(
                    Finding(
                        CheckOutcome.FAILED,
                        Target("page", page.page_id),
                        {"reason": "MANIFEST_MISMATCH"},
                    )
                )
            for file in page.files:
                if file.outcome == "ok":
                    continue
                outcome = CheckOutcome.ERROR if file.outcome == "error" else CheckOutcome.FAILED
                findings.append(
                    Finding(outcome, Target("file", file.file_id), {"reason": file.outcome.upper()})
                )
        return findings or [_PASSED]


def _files_of(context: CheckContext) -> Sequence[FileExamination]:
    return [f for page in context.examinations or () if page.examined for f in page.files]


def _unexamined(context: CheckContext) -> list[Finding]:
    """A page whose files were not read is never taken for clean (INV-11)."""
    return [
        Finding(CheckOutcome.ERROR, Target("page", p.page_id), {"reason": "NOT_EXAMINED"})
        for p in context.examinations or ()
        if not p.examined
    ]


class SecurityFormats:
    """Only the types the platform accepts, and no active content (JavaScript, launch, forms)
    in a PDF. A file that was not read is `error`, one that cannot be parsed `uncertain`."""

    code = "security.formats"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        if context.examinations is None:
            return [_NOT_AVAILABLE]
        findings = _unexamined(context)
        for file in _files_of(context):
            target = Target("file", file.file_id)
            found = file.inspection
            if file.outcome != "ok" or found is None:
                findings.append(Finding(CheckOutcome.ERROR, target, _NOT_READ))
            elif found.media_type not in ALLOWED_MEDIA_TYPES:
                findings.append(
                    Finding(CheckOutcome.FAILED, target, {"reason": "TYPE_NOT_ALLOWED"})
                )
            elif found.media_type.split("/")[0] != file.media_type.split("/")[0]:
                findings.append(
                    Finding(CheckOutcome.FAILED, target, {"reason": "MEDIA_TYPE_MISMATCH"})
                )
            elif not found.readable:
                findings.append(Finding(CheckOutcome.UNCERTAIN, target, {"reason": "UNREADABLE"}))
            elif found.active_content:
                findings.append(
                    Finding(
                        CheckOutcome.FAILED,
                        target,
                        {"reason": "ACTIVE_CONTENT", "kinds": list(found.active_content)},
                    )
                )
        return findings or [_PASSED]


def _unexpected(file: FileExamination, found: Inspection) -> dict[str, int]:
    """The PDF/A of a page carries the PDF blocks of the page as attachments (PDF/A-3b, E5.2): those
    are its content, not hidden metadata."""
    expected = {"attachments"} if file.role == "archival_rendition" else set()
    return {k: n for k, n in found.hidden_metadata.items() if k not in expected}


class HiddenMetadata:
    """Properties, comments, annotations, attachments, EXIF or XMP that name a person or a place.
    The archived file keeps them (INV-1) and the copy will not (E11): until a person decides, a
    file that carries some is `uncertain` (E10.4). Audio is not inspected yet: `skipped`."""

    code = "hidden_metadata.strip"
    version = 1

    def run(self, context: CheckContext, policy: Policy) -> Sequence[Finding]:
        if context.examinations is None:
            return [_NOT_AVAILABLE]
        findings = _unexamined(context)
        for file in _files_of(context):
            target = Target("file", file.file_id)
            found = file.inspection
            if file.outcome != "ok" or found is None:
                findings.append(Finding(CheckOutcome.ERROR, target, _NOT_READ))
            elif not found.inspectable:
                findings.append(Finding(CheckOutcome.SKIPPED, target, {"reason": "NOT_AVAILABLE"}))
            elif not found.readable:
                findings.append(Finding(CheckOutcome.UNCERTAIN, target, {"reason": "UNREADABLE"}))
            elif hidden := _unexpected(file, found):
                findings.append(
                    Finding(
                        CheckOutcome.UNCERTAIN,
                        target,
                        {"kinds": sorted(hidden), "count": sum(hidden.values())},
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
        IntegrityHash(),
        SecurityFormats(),
        HiddenMetadata(),
        SignaturesPhase2(),
    )
}
