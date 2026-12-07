"""Rules of a source (E4.5a, SEC-12): closed type list, web URL only, bounded sizes."""

from __future__ import annotations

from typing import Any

import pytest

from kimoko.core.errors import KimokoError
from kimoko.modules.provenance.api import NewSource, validate_locator, validate_source


def _source(**fields: Any) -> NewSource:  # Any: any field of the dataclass
    return NewSource(**({"source_type": "book", "reference_text": "Ouvrage, 1998"} | fields))


@pytest.mark.parametrize(
    "url", [None, "http://example.org", "https://example.org/a?b=1#c", "https://[2001:db8::1]/"]
)
def test_a_web_url_is_accepted(url: str | None):
    validate_source(_source(url=url))


@pytest.mark.parametrize(
    "fields",
    [
        {"source_type": "blog"},
        {"reference_text": "   "},
        {"reference_text": "x" * 4001},
        {"url": "ftp://example.org"},
        {"url": "javascript:alert(1)"},
        {"url": "file:///etc/passwd"},
        {"url": "https://"},
        {"url": "https://exa mple.org"},
        {"url": "https://example.org/\n"},
        {"url": "https://[broken"},
        {"url": "https://example.org/" + "a" * 2000},
        {"csl_json": {"title": "x" * 17000}},
    ],
)
def test_an_invalid_source_is_refused(fields: dict[str, Any]):
    with pytest.raises(KimokoError):
        validate_source(_source(**fields))


def test_a_locator_is_bounded():
    validate_locator("min. 12:30")
    with pytest.raises(KimokoError):
        validate_locator("x" * 501)
