"""`WeasyPrintRenderer` and `VeraPdfValidator` on real pages (E5.2b; R5, INV-11, ADR 0029).

Run inside the image by `rendition_probe.py` (see `conftest.py`): never skipped.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

pytestmark = pytest.mark.docker


@pytest.fixture(scope="module")
def seen(probe: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
    return probe("rendition_probe.py")


def test_a_page_with_every_kind_of_block_is_a_valid_pdfa_3b(seen: dict[str, Any]) -> None:
    page = seen["full_page"]
    assert page["is_pdf"]
    assert page["outcome"] == "passed", page["detail"]


def test_the_pdf_of_a_block_is_attached_and_no_brand_is_sealed(seen: dict[str, Any]) -> None:
    page = seen["full_page"]
    assert page["has_attachment"]
    assert page["mentions_brand"] is False  # CLAUDE.md §0.3


def test_a_typical_preview_stays_inside_its_time_budget(seen: dict[str, Any]) -> None:
    # API_SPECIFICATION.md §9.1: PREVIEW_TIMEOUT past 10 s. Validation (the JVM) dominates.
    assert seen["typical_outcome"] == "passed"
    assert seen["typical_render_seconds"] + seen["typical_validate_seconds"] < 10


def test_warming_up_removes_the_cold_start_of_the_first_preview(seen: dict[str, Any]) -> None:
    # Cold, the first render takes 4 to 8 s (process start, font cache).
    assert seen["first_render_after_warm_up_seconds"] < 2


def test_a_character_without_font_is_never_sealed_as_a_blank_box(seen: dict[str, Any]) -> None:
    assert seen["missing_glyph"] == "failed"


@pytest.mark.parametrize("name", ["not_a_pdf", "empty", "no_java"])
def test_a_validator_that_cannot_decide_never_says_passed(seen: dict[str, Any], name: str) -> None:
    assert seen[name] in {"failed", "error"}  # INV-11


def test_a_validator_that_overruns_is_an_error(seen: dict[str, Any]) -> None:
    assert seen["validator_timeout"] == ["error", "timeout"]


def test_an_unreadable_or_oversized_image_is_refused_with_a_stable_code(
    seen: dict[str, Any],
) -> None:
    assert seen["broken_image"] == "image_unreadable"
    assert seen["huge_image"] == "image_too_large"


def test_an_overrunning_render_is_killed_and_the_next_one_is_served(seen: dict[str, Any]) -> None:
    assert seen["render_timeout"] == "timeout"
    assert seen["after_timeout"] == "rendered"


def test_the_pdfa_we_produce_has_no_active_content_and_no_hidden_metadata(
    seen: dict[str, Any],
) -> None:
    """What `security.formats` and `hidden_metadata.strip` read in it (E10.3c2, ADR 0063): the PDF
    blocks of the page are its attachments, nothing else."""
    assert seen["inspection_plain"] == {
        "media_type": "application/pdf",
        "readable": True,
        "active_content": [],
        "hidden_metadata": {},
    }
    full = seen["inspection_full"]
    assert full["readable"]
    assert full["active_content"] == []
    assert full["hidden_metadata"] == {"attachments": 1}  # the one PDF block of the page
