"""Native text of a block (E6.1a; H-20): only a block of type `text` has some."""

from __future__ import annotations

import pytest

from kimoko.modules.ingestion.domain.native_text import (
    ENGINE,
    ENGINE_VERSION,
    NATIVE_QUALITY,
    native_text,
)


def test_a_text_block_gives_its_text_without_the_blanks_around_it():
    assert native_text("text", "  Le marché de Brazzaville\n") == "Le marché de Brazzaville"


@pytest.mark.parametrize("plain", [None, "", "   \n\t"])
def test_a_text_block_with_nothing_in_it_gives_nothing(plain: str | None):
    assert native_text("text", plain) is None


@pytest.mark.parametrize("block_type", ["image", "pdf", "audio"])
def test_a_file_block_has_no_native_text(block_type: str):
    assert native_text(block_type, "Légende") is None


def test_the_run_is_named_and_native_text_is_not_a_guess():
    assert (ENGINE, ENGINE_VERSION, NATIVE_QUALITY) == ("native-text", "1", 1.0)
