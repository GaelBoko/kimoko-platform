"""The files of a public copy, and the checks replayed on them (E11.2c1; R16; INV-11; ADR 0062 §5,
0063, 0067, 0069).

A public file is made by the publisher, never copied from the private zone as it is (CLAUDE.md
§10.2): the cleaned PDF of a whole page, the thumbnail of the page, the thumbnail and the light copy
of an image block. Before it leaves, the rules that bear on a file are run again *on the file
made*, with the same code as the campaign (`security.formats`, `hidden_metadata.strip`), and its
hash is computed again (`integrity.hash`). Only `passed` lets a file go (INV-11): anything else
refuses the copy of the page, with the codes of the checks and their outcomes, never a value of the
file (DB-17).

The generated file is not an archived one: its role is `public_copy`, so an attachment is hidden
metadata here (a PDF/A of a page carries its PDF blocks as attachments, ADR 0063; its copy does not,
ADR 0067).

E11.2c2 (ADR 0070): the partial copy and the PDF of a block are files like the others. The public
text and the word positions are made from our own strings: only their type and hash are checked.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Final
from uuid import UUID

from kimoko.modules.publication.domain.checking import (
    CheckContext,
    FileExamination,
    PageExamination,
    Policy,
)
from kimoko.modules.publication.domain.checks import CheckOutcome, Severity
from kimoko.modules.publication.domain.inspection import inspect
from kimoko.modules.publication.domain.rules import REGISTRY

__all__ = [
    "CLEANING_POLICY_VERSION",
    "REPLAYED_CHECKS",
    "TEXT_MEDIA_TYPES",
    "PublicCopyError",
    "PublicFile",
    "PublicFileKind",
    "ReplayFinding",
    "replay_checks",
    "require_clean",
]

# `public_representation.cleaning_policy_version`: a copy is made again when this changes (§9.13).
CLEANING_POLICY_VERSION: Final = 1
REPLAYED_CHECKS: Final = ("security.formats", "hidden_metadata.strip")
_INTEGRITY: Final = "integrity.hash"
_FORMATS: Final = "security.formats"
_ROLE: Final = "public_copy"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()  # as `core.hashing.sha256_hex`


class PublicFileKind(StrEnum):
    """`public_representation.kind` (DATABASE_DESIGN.md §12)."""

    PUBLIC_COPY = "public_copy"
    LIGHT_COPY = "light_copy"
    THUMBNAIL = "thumbnail"
    PUBLIC_TEXT = "public_text"
    WORD_POSITIONS = "word_positions"


TEXT_MEDIA_TYPES: Final = {
    PublicFileKind.PUBLIC_TEXT: "text/plain; charset=utf-8",
    PublicFileKind.WORD_POSITIONS: "application/json",
}


@dataclass(frozen=True, slots=True)
class PublicFile:
    kind: PublicFileKind
    data: bytes
    media_type: str  # `public_representation.format`
    sha256: str
    block_id: UUID | None = None  # the media of a block; `None` for the files of the page
    page_count: int | None = None
    reused_archival_file: bool = False  # R16: the archived PDF/A, cleaned

    @classmethod
    def of(
        cls,
        kind: PublicFileKind,
        data: bytes,
        media_type: str,
        *,
        block_id: UUID | None = None,
        page_count: int | None = None,
        reused_archival_file: bool = False,
    ) -> PublicFile:
        return cls(
            kind, data, media_type, _sha256(data), block_id, page_count, reused_archival_file
        )


@dataclass(frozen=True, slots=True)
class ReplayFinding:
    check: str
    outcome: CheckOutcome
    file_index: int  # in the files given


class PublicCopyError(Exception):
    """No public copy for the page: `unreadable`, `too_large`, `timeout` (the file could not be
    made) or `checks_not_passed` (`findings` says which check, on which file)."""

    def __init__(self, code: str, findings: tuple[ReplayFinding, ...] = ()) -> None:
        super().__init__(code)
        self.code = code
        self.findings = findings


def replay_checks(
    page_id: UUID, files: Sequence[PublicFile], today: date
) -> tuple[ReplayFinding, ...]:
    """What is not `passed` on the files made for `page_id`; empty when every file may go."""
    found: list[ReplayFinding] = [
        ReplayFinding(_INTEGRITY, CheckOutcome.FAILED, index)
        for index, file in enumerate(files)
        if _sha256(file.data) != file.sha256
    ]
    # The text files are made from our own strings (E11.2c2, ADR 0070): no tool reads metadata in
    # them and `security.formats` would refuse their type; only their type and hash are checked.
    media = [index for index, file in enumerate(files) if file.kind not in TEXT_MEDIA_TYPES]
    found.extend(
        ReplayFinding(_FORMATS, CheckOutcome.FAILED, index)
        for index, file in enumerate(files)
        if file.kind in TEXT_MEDIA_TYPES and file.media_type != TEXT_MEDIA_TYPES[file.kind]
    )
    examination = PageExamination(
        page_id=page_id,
        examined=True,
        sealed=True,
        files=tuple(
            FileExamination(
                file_id=UUID(int=index),
                media_type=files[index].media_type,
                role=_ROLE,
                outcome="ok",
                inspection=inspect(files[index].data),
            )
            for index in media
        ),
    )
    context = CheckContext(
        request_id=page_id,
        today=today,
        license=None,
        page_ids=(page_id,),
        blocks=(),
        examinations=(examination,),
    )
    for code in REPLAYED_CHECKS:
        check = REGISTRY[code]
        policy = Policy(page_id, code, check.version, Severity.BLOCKING, rejects_definitively=False)
        for finding in check.run(context, policy):
            if finding.outcome is CheckOutcome.PASSED:
                continue
            target = finding.target
            # A finding on the page or the request (never expected here) refuses every file.
            indexes = [target.id.int] if target.type == "file" and target.id else media
            found.extend(ReplayFinding(code, finding.outcome, index) for index in indexes)
    return tuple(found)


def require_clean(page_id: UUID, files: Sequence[PublicFile], today: date) -> None:
    """`PublicCopyError('checks_not_passed')` unless every replayed check is `passed` (INV-11)."""
    findings = replay_checks(page_id, files, today)
    if findings:
        raise PublicCopyError("checks_not_passed", findings)
