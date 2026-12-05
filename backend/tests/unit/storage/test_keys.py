"""Content-addressed keys and file vocabulary (E3.1b; DATABASE_DESIGN.md §7)."""

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.modules.storage.domain.keys import (
    FileRole,
    ScanState,
    content_key,
    is_sha256,
    is_valid_key,
)

ORG = UUID("0193a1b2-0000-7000-8000-000000000001")
DOC = UUID("0193a1b2-0000-7000-8000-000000000002")
PAGE = UUID("0193a1b2-0000-7000-8000-000000000003")
SHA = "ab" * 32


def test_the_key_names_the_content_and_its_scope():
    assert content_key(ORG, role=FileRole.IMPORT_ORIGINAL, sha256=SHA, extension="PDF") == (
        f"{ORG}/import_original/{SHA}.pdf"
    )
    assert content_key(ORG, DOC, PAGE, role=FileRole.BLOCK_FILE, sha256=SHA, extension=".png") == (
        f"{ORG}/{DOC}/{PAGE}/block_file/{SHA}.png"
    )


def test_same_content_same_key():
    args = {"role": FileRole.MANIFEST, "sha256": SHA, "extension": "json"}
    assert content_key(ORG, **args) == content_key(ORG, **args)


@pytest.mark.parametrize("sha256", ["", "AB" * 32, "ab" * 31, "zz" * 32])
def test_a_bad_hash_is_refused(sha256: str):
    assert not is_sha256(sha256)
    with pytest.raises(ValueError, match="sha256"):
        content_key(ORG, role=FileRole.MANIFEST, sha256=sha256, extension="json")


@pytest.mark.parametrize("extension", ["", "../x", "a b", "waytoolongext", "é"])
def test_a_bad_extension_is_refused(extension: str):
    with pytest.raises(ValueError, match="extension"):
        content_key(ORG, role=FileRole.MANIFEST, sha256=SHA, extension=extension)


@pytest.mark.parametrize(
    ("key", "valid"),
    [("a/b", True), ("", False), ("/a", False), ("a/../b", False), ("a..b/c", True)],
)
def test_key_validity_matches_the_database_rule(key: str, valid: bool):
    assert is_valid_key(key) is valid


def test_only_pending_and_scanning_are_not_final():
    assert {s for s in ScanState if not s.is_final} == {ScanState.PENDING, ScanState.SCANNING}
