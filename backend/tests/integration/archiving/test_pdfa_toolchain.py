"""PDF/A toolchain of the `kimoko-backend` image: WeasyPrint, fonts, veraPDF (E5.2a, ADR 0029).

These tools are not installable on a developer's Windows host, so the test runs `pdfa_probe.py`
inside the image (see `conftest.py`). It is never skipped: without Docker it fails.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

pytestmark = pytest.mark.docker


@pytest.fixture(scope="module")
def observations(probe: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
    return probe("pdfa_probe.py")


def test_the_rendered_page_passes_verapdf_as_pdfa_3b(observations: dict[str, Any]) -> None:
    # Text in four scripts, an image and an attached file.
    assert observations["valid"], observations["report"]
    assert observations["noto"]


def test_the_validator_refuses_what_is_not_pdfa(observations: dict[str, Any]) -> None:
    assert observations["plain_pdf_valid"] is False


def test_a_character_without_font_is_refused(observations: dict[str, Any]) -> None:
    assert observations["missing_glyph_valid"] is False


def test_rendering_reaches_neither_the_network_nor_the_files_of_the_host(
    observations: dict[str, Any],
) -> None:
    assert observations["refused"] == ["file", "http"]
