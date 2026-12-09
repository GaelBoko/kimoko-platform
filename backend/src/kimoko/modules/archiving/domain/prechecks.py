"""Checks before archiving a page (R5, DOMAIN_MODEL.md §9.5, §8.3; INV-11, ADR 0032; pure).

A fixed list of seven checks, in a fixed order. Every check answers with one outcome and only
`passed` is a success (INV-11): a scan still running is `uncertain`, a file the service could not
describe is `error`, and neither lets a page be archived. The caller (service) loads the page,
its blocks, their sources and consents, decides which consents are still valid today (the clock
belongs to the service), and gives plain dataclasses: this module knows no database.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Final
from uuid import UUID

__all__ = [
    "CHECK_CODES",
    "MESSAGE_KEYS",
    "CheckOutcome",
    "PrecheckBlock",
    "PrecheckConsent",
    "PrecheckFile",
    "PrecheckPage",
    "PrecheckResult",
    "can_archive",
    "run_prechecks",
]


class CheckOutcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    UNCERTAIN = "uncertain"
    ERROR = "error"
    SKIPPED = "skipped"


CHECK_CODES: Final = (
    "title_present",
    "date_or_undated",
    "author_present",
    "source_or_unsourced_accepted",
    "rights_and_consents",
    "files_clean",
    "at_least_one_block",
)
_PRECISIONS: Final = frozenset({"day", "month", "year", "decade"})
_FILE_BLOCKS: Final = frozenset({"image", "pdf", "audio"})

# Every message a check can give, to be present in both catalogues (a test enforces it).
MESSAGE_KEYS: Final = frozenset(
    {f"archiving.precheck.{code}.failed" for code in CHECK_CODES}
    | {"archiving.precheck.files_clean.uncertain", "archiving.precheck.error"}
)


@dataclass(frozen=True, slots=True)
class PrecheckFile:
    media_type: str | None
    scan_state: str  # `ScanState` value


@dataclass(frozen=True, slots=True)
class PrecheckBlock:
    id: UUID
    type: str  # `text`, `image`, `pdf`, `audio`
    sensitivity: str
    sacred_archive_requested: bool
    text_plain: str | None
    has_source: bool
    file: PrecheckFile | None  # None for a file block: the service could not describe it


@dataclass(frozen=True, slots=True)
class PrecheckConsent:
    block_id: UUID | None  # None: a consent of the page
    subject_kind: str
    consent_type: str
    scope: str
    has_proof: bool
    valid: bool  # neither revoked nor expired today


@dataclass(frozen=True, slots=True)
class PrecheckPage:
    title: str
    date_precision: str
    date_start: date | None
    author_label: str | None
    unsourced_accepted: bool


@dataclass(frozen=True, slots=True)
class PrecheckResult:
    code: str
    outcome: CheckOutcome
    message_key: str | None = None  # None when passed
    params: Mapping[str, object] = field(default_factory=dict)
    block_ids: tuple[UUID, ...] = ()


def _passed(code: str) -> PrecheckResult:
    return PrecheckResult(code, CheckOutcome.PASSED)


def _failed(code: str, blocks: Sequence[UUID] = ()) -> PrecheckResult:
    return PrecheckResult(
        code,
        CheckOutcome.FAILED,
        f"archiving.precheck.{code}.failed",
        {"count": len(blocks)},
        tuple(blocks),
    )


def _error(code: str) -> PrecheckResult:
    return PrecheckResult(code, CheckOutcome.ERROR, "archiving.precheck.error")


def _title(page: PrecheckPage) -> PrecheckResult:
    return _passed("title_present") if page.title.strip() else _failed("title_present")


def _date(page: PrecheckPage) -> PrecheckResult:
    code = "date_or_undated"
    if page.date_precision == "undated":
        return _passed(code)  # « non datée » is an answer, the default one
    if page.date_precision not in _PRECISIONS:
        return _error(code)
    return _passed(code) if page.date_start is not None else _failed(code)


def _author(page: PrecheckPage) -> PrecheckResult:
    present = page.author_label is not None and page.author_label.strip() != ""
    return _passed("author_present") if present else _failed("author_present")


def _sources(page: PrecheckPage, blocks: Sequence[PrecheckBlock]) -> PrecheckResult:
    code = "source_or_unsourced_accepted"
    bare = [block.id for block in blocks if not block.has_source]
    if not bare or page.unsourced_accepted:
        return _passed(code)
    return _failed(code, bare)


def _covers(consent: PrecheckConsent, block: PrecheckBlock) -> bool:
    return consent.valid and consent.block_id in (None, block.id)


def _rights_settled(block: PrecheckBlock, consents: Sequence[PrecheckConsent]) -> bool:
    """§8.3. A consent of the page covers its blocks, except for a sacred knowledge, which only a
    consent given for that very block can cover (the most restrictive reading, ADR 0032)."""
    if block.sensitivity == "identifiable_person":
        return any(c.subject_kind == "person" for c in consents if _covers(c, block))
    if block.sensitivity == "community_knowledge":
        return any(
            c.subject_kind == "community" and c.has_proof for c in consents if _covers(c, block)
        )
    if block.sensitivity == "sacred":
        return block.sacred_archive_requested and any(
            c.block_id == block.id
            and c.valid
            and c.consent_type == "community_fpic"
            and c.scope == "archive_only"
            and c.has_proof
            for c in consents
        )
    return True  # none, personal_data and restricted are free to archive


def _rights(blocks: Sequence[PrecheckBlock], consents: Sequence[PrecheckConsent]) -> PrecheckResult:
    code = "rights_and_consents"
    unsettled = [block.id for block in blocks if not _rights_settled(block, consents)]
    return _failed(code, unsettled) if unsettled else _passed(code)


def _file_outcome(block: PrecheckBlock) -> CheckOutcome:
    file = block.file
    if file is None:
        return CheckOutcome.ERROR
    if file.scan_state in {"pending", "scanning"}:
        return CheckOutcome.UNCERTAIN
    if file.scan_state != "clean" or file.media_type is None:
        return CheckOutcome.FAILED
    family_ok = {
        "image": file.media_type.startswith("image/"),
        "pdf": file.media_type == "application/pdf",
        "audio": file.media_type.startswith("audio/"),
    }[block.type]
    return CheckOutcome.PASSED if family_ok else CheckOutcome.FAILED


def _files(blocks: Sequence[PrecheckBlock]) -> PrecheckResult:
    code = "files_clean"
    outcomes = {block.id: _file_outcome(block) for block in blocks if block.type in _FILE_BLOCKS}
    # A refusal outranks a doubt, which outranks a failure to look.
    for outcome in (CheckOutcome.FAILED, CheckOutcome.ERROR, CheckOutcome.UNCERTAIN):
        ids = tuple(block for block, seen in outcomes.items() if seen is outcome)
        if not ids:
            continue
        if outcome is CheckOutcome.FAILED:
            return _failed(code, ids)
        if outcome is CheckOutcome.ERROR:
            return PrecheckResult(
                code, outcome, "archiving.precheck.error", {"count": len(ids)}, ids
            )
        return PrecheckResult(
            code, outcome, "archiving.precheck.files_clean.uncertain", {"count": len(ids)}, ids
        )
    return _passed(code)


def _has_content(block: PrecheckBlock) -> bool:
    if block.type == "text":
        return block.text_plain is not None and block.text_plain.strip() != ""
    return block.type in _FILE_BLOCKS


def _content(blocks: Sequence[PrecheckBlock]) -> PrecheckResult:
    code = "at_least_one_block"
    return _passed(code) if any(_has_content(block) for block in blocks) else _failed(code)


def run_prechecks(
    page: PrecheckPage,
    blocks: Sequence[PrecheckBlock],
    consents: Sequence[PrecheckConsent],
) -> tuple[PrecheckResult, ...]:
    return (
        _title(page),
        _date(page),
        _author(page),
        _sources(page, blocks),
        _rights(blocks, consents),
        _files(blocks),
        _content(blocks),
    )


def can_archive(results: Sequence[PrecheckResult]) -> bool:
    """Only `passed` counts, for every check, including those added after these seven (INV-11)."""
    return bool(results) and all(result.outcome is CheckOutcome.PASSED for result in results)
