"""Verification of the seal of an archived page (E5.8, API-08, INV-1; pure).

Two questions: are the stored objects those that were sealed (answered by their digests, object by
object), and does the page in the database still say what its manifest says (`SealedDigests`,
compared here). Only `ok` is a success (as for a check, INV-11).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal

__all__ = [
    "BlockDigest",
    "Integrity",
    "IntegrityOutcome",
    "SealedDigests",
    "integrity_of",
    "parse_manifest",
]

IntegrityOutcome = Literal["ok", "failed", "error", "never_checked"]
_FAILURES: Final = frozenset({"mismatch", "missing", "unreadable"})


@dataclass(frozen=True, slots=True)
class BlockDigest:
    position: int
    type: str
    content_sha256: str | None  # `text` blocks
    file_sha256: str | None  # `image`, `pdf` and `audio` blocks


@dataclass(frozen=True, slots=True)
class SealedDigests:
    """The digests a manifest commits to, or those of the page as the database holds it."""

    rendition_sha256: str
    blocks: tuple[BlockDigest, ...]  # by position


def parse_manifest(content: bytes) -> SealedDigests | None:
    """The digests of a manifest; `None` if it does not have the shape of one."""
    try:
        manifest = json.loads(content)
        blocks = tuple(
            BlockDigest(
                position=block["position"],
                type=block["type"],
                content_sha256=block.get("content_sha256"),
                file_sha256=block["file"]["sha256"] if "file" in block else None,
            )
            for block in manifest["blocks"]
        )
        return SealedDigests(manifest["archival_rendition"]["sha256"], blocks)
    except (ValueError, KeyError, TypeError):
        return None


@dataclass(frozen=True, slots=True)
class Integrity:
    outcome: IntegrityOutcome
    checked_at: datetime | None  # when the oldest of the latest checks ran


def integrity_of(latest: Sequence[tuple[str, datetime] | None]) -> Integrity:
    """The state of a page from the latest check of each of its files (`None`: never checked).

    A known failure wins; then a file never checked; then a check that could not run."""
    done = [check for check in latest if check is not None]
    oldest = min((at for _, at in done), default=None)
    if any(outcome in _FAILURES for outcome, _ in done):
        return Integrity("failed", oldest)
    if not latest or len(done) < len(latest):
        return Integrity("never_checked", None)
    if any(outcome != "ok" for outcome, _ in done):
        return Integrity("error", oldest)
    return Integrity("ok", oldest)
