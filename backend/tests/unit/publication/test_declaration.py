"""The declaration of responsibility (E10.1; R14)."""

from __future__ import annotations

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.i18n import has_message
from kimoko.modules.publication.domain.declaration import (
    CURRENT_DECLARATION_VERSION,
    declaration_key,
    require_declaration,
)


def test_the_declaration_in_force_has_its_text_in_both_catalogues():
    key = declaration_key(CURRENT_DECLARATION_VERSION)
    assert key == "publication.declaration.2026-11"
    assert has_message(key, "fr")
    assert has_message(key, "en")


def test_the_declaration_in_force_accepted_is_enough():
    require_declaration(CURRENT_DECLARATION_VERSION, True)


@pytest.mark.parametrize(
    ("version", "accepted"),
    [(CURRENT_DECLARATION_VERSION, False), ("2020-01", True), ("", True)],
)
def test_a_refused_or_outdated_declaration_is_a_422(version: str, accepted: bool):
    with pytest.raises(KimokoError) as raised:
        require_declaration(version, accepted)
    assert raised.value.code is ErrorCode.DECLARATION_REQUIRED
    assert raised.value.status == 422
