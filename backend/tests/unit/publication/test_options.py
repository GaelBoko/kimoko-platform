"""Options of a publication request (E10.2a)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.publication.domain.options import RequestOptions, validate_options

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


def test_the_texts_are_trimmed_and_a_blank_note_is_dropped():
    checked = validate_options(
        RequestOptions(public_title="  Titre  ", public_description="   ", license=" CC-BY "),
        now=NOW,
    )
    assert checked.public_title == "Titre"
    assert checked.public_description is None
    assert checked.license == "CC-BY"
    assert checked.download_terms == "view_only"
    assert checked.include_future_pages is True


@pytest.mark.parametrize(
    ("options", "field"),
    [
        (RequestOptions(public_title=" "), "public_title"),
        (RequestOptions(public_title="x" * 301), "public_title"),
        (RequestOptions(public_title="t", public_description="x" * 5001), "public_description"),
        (RequestOptions(public_title="t", license="x" * 101), "license"),
        (RequestOptions(public_title="t", download_terms="all"), "download_terms"),
        (RequestOptions(public_title="t", expires_at=NOW), "expires_at"),
        (RequestOptions(public_title="t", expires_at=NOW - timedelta(days=1)), "expires_at"),
    ],
)
def test_an_invalid_option_names_its_field(options: RequestOptions, field: str):
    with pytest.raises(KimokoError) as refused:
        validate_options(options, now=NOW)
    assert refused.value.code is ErrorCode.VALIDATION_ERROR
    assert [e.field for e in refused.value.field_errors] == [field]


def test_an_expiry_in_the_future_is_kept():
    expires = NOW + timedelta(days=30)
    assert validate_options(RequestOptions("t", expires_at=expires), now=NOW).expires_at == expires
