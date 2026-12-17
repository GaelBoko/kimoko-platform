"""The pure rules of the verification of a seal (E5.8)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from kimoko.modules.archiving.domain.verification import (
    BlockDigest,
    SealedDigests,
    integrity_of,
    parse_manifest,
)

NOW = datetime(2026, 12, 11, 10, tzinfo=UTC)
LATER = NOW + timedelta(seconds=1)


def test_the_digests_of_a_manifest_are_those_of_its_rendition_and_blocks():
    manifest = {
        "archival_rendition": {"sha256": "r"},
        "blocks": [
            {"position": 1, "type": "text", "content_sha256": "t"},
            {"position": 2, "type": "image", "file": {"sha256": "i"}},
        ],
    }
    assert parse_manifest(json.dumps(manifest).encode()) == SealedDigests(
        "r", (BlockDigest(1, "text", "t", None), BlockDigest(2, "image", None, "i"))
    )


@pytest.mark.parametrize("content", [b"", b"[]", b"{}", b'{"blocks": 3}', b"\xff"])
def test_what_is_not_a_manifest_has_no_digests(content: bytes):
    assert parse_manifest(content) is None


@pytest.mark.parametrize(
    ("latest", "outcome", "checked_at"),
    [
        ([("ok", LATER), ("ok", NOW)], "ok", NOW),
        ([("ok", NOW), None], "never_checked", None),
        ([], "never_checked", None),
        ([("ok", NOW), ("error", LATER)], "error", NOW),
        ([("mismatch", LATER), None], "failed", LATER),  # a known failure is never hidden
        ([("error", NOW), ("missing", LATER)], "failed", NOW),
        ([("unreadable", NOW)], "failed", NOW),
    ],
)
def test_only_files_all_checked_and_intact_are_ok(latest, outcome, checked_at):
    result = integrity_of(latest)
    assert (result.outcome, result.checked_at) == (outcome, checked_at)
