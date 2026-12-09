"""Fingerprint of a draft as the preview shows it (R5, E5.3; pure).

`draft_hash` ties the confirmation of an archiving to what the person previewed: the token carries
it, and a draft whose hash changed since is `ARCHIVE_TOKEN_STALE`. It covers everything that can
change the sealed content: page metadata, blocks in order (text, file digest, caption, language,
sensitivity, sources) and the consents that apply, with whether each is valid today. It leaves out
modification times, the scan state (the checks replay it at archiving) and display names. The JSON
is canonical (sorted keys, no spaces, UTF-8), the SHA-256 is over those bytes.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final
from uuid import UUID

__all__ = ["DraftBlock", "DraftConsent", "DraftContent", "draft_hash"]

VERSION: Final = 1


@dataclass(frozen=True, slots=True)
class DraftConsent:
    id: UUID
    block_id: UUID | None
    subject_kind: str
    consent_type: str
    scope: str
    proof_file_id: UUID | None
    valid: bool


@dataclass(frozen=True, slots=True)
class DraftBlock:
    id: UUID
    position: int
    type: str
    language: str
    caption: str | None
    text_content: Mapping[str, object] | None
    file_sha256: str | None
    sensitivity: str
    sacred_archive_requested: bool
    source_ids: tuple[tuple[UUID, str | None], ...]  # (source, locator)


@dataclass(frozen=True, slots=True)
class DraftContent:
    page_id: UUID
    document_id: UUID
    title: str
    section_label: str | None
    date_start: date | None
    date_end: date | None
    date_precision: str
    author_label: str | None
    unsourced_accepted: bool
    corrects_page_id: UUID | None
    blocks: tuple[DraftBlock, ...]
    consents: tuple[DraftConsent, ...]


def _canonical(content: DraftContent) -> bytes:
    def day(value: date | None) -> str | None:
        return None if value is None else value.isoformat()

    blocks: Sequence[object] = [
        {
            "id": str(b.id),
            "position": b.position,
            "type": b.type,
            "language": b.language,
            "caption": b.caption,
            "text": b.text_content,
            "file": b.file_sha256,
            "sensitivity": b.sensitivity,
            "sacred": b.sacred_archive_requested,
            "sources": sorted([str(s), loc] for s, loc in b.source_ids),
        }
        for b in sorted(content.blocks, key=lambda b: b.position)
    ]
    consents = sorted(
        (
            {
                "id": str(c.id),
                "block": None if c.block_id is None else str(c.block_id),
                "subject": c.subject_kind,
                "type": c.consent_type,
                "scope": c.scope,
                "proof": None if c.proof_file_id is None else str(c.proof_file_id),
                "valid": c.valid,
            }
            for c in content.consents
        ),
        key=lambda c: str(c["id"]),
    )
    document = {
        "v": VERSION,
        "page": str(content.page_id),
        "document": str(content.document_id),
        "title": content.title,
        "section": content.section_label,
        "date": [day(content.date_start), day(content.date_end), content.date_precision],
        "author": content.author_label,
        "unsourced_accepted": content.unsourced_accepted,
        "corrects": None if content.corrects_page_id is None else str(content.corrects_page_id),
        "blocks": blocks,
        "consents": consents,
    }
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def draft_hash(content: DraftContent) -> str:
    return hashlib.sha256(_canonical(content)).hexdigest()
