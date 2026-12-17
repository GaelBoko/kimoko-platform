"""What the purge of the archive recognises as its own (E5.7a, ADR 0037)."""

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.modules.storage.domain.keys import FileRole, content_key
from kimoko.modules.storage.domain.orphans import owner_of

ORG, DOCUMENT, PAGE = UUID(int=1), UUID(int=2), UUID(int=3)


@pytest.mark.parametrize("role", list(FileRole))
def test_a_key_of_the_archiving_names_its_organisation_and_page(role: FileRole):
    key = content_key(ORG, DOCUMENT, PAGE, role=role, sha256="a" * 64, extension="pdf")
    assert owner_of(key) == (ORG, PAGE)


GOOD = f"{ORG}/{DOCUMENT}/{PAGE}/manifest/{'a' * 64}.json"


@pytest.mark.parametrize(
    "key",
    [
        "_init-check/object-lock-probe",
        f"{ORG}/manifest/{'a' * 64}.json",  # no document nor page
        GOOD.replace("manifest", "unknown_role"),
        GOOD.replace("a" * 64, "a" * 63),
        GOOD.upper(),
        f"backup/{GOOD}",
        f"{GOOD}/more",
        f"{GOOD}\n",
        "",
    ],
)
def test_any_other_key_belongs_to_nobody_and_is_kept(key: str):
    assert owner_of(key) is None
