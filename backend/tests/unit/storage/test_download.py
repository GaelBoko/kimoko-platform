"""Signed download links (E3.5; SEC-10): signature, expiry, forgery."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from kimoko.modules.storage.domain.download import (
    DownloadClaims,
    InvalidDownloadLinkError,
    inline_allowed,
    sign,
    unverified_claims,
    verified_claims,
)

KEY = b"k" * 32
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
CLAIMS = DownloadClaims(
    UUID("0193a1b2-0000-7000-8000-0000000035a1"),
    UUID("0193a1b2-0000-7000-8000-0000000035a2"),
    NOW + timedelta(seconds=60),
    True,
    "été & notes.pdf",
)


def test_a_signed_link_round_trips():
    token = sign(KEY, CLAIMS)
    assert unverified_claims(token) == verified_claims(KEY, token, NOW)
    assert verified_claims(KEY, token, NOW) == CLAIMS


def test_a_link_expires():
    token = sign(KEY, CLAIMS)
    with pytest.raises(InvalidDownloadLinkError):
        verified_claims(KEY, token, NOW + timedelta(seconds=60))


def test_another_key_or_a_tampered_link_is_refused():
    token = sign(KEY, CLAIMS)
    with pytest.raises(InvalidDownloadLinkError):
        verified_claims(b"x" * 32, token, NOW)
    payload, _, signature = token.partition(".")
    other = sign(
        KEY,
        DownloadClaims(
            CLAIMS.organization_id, CLAIMS.file_id, CLAIMS.expires_at + timedelta(days=1), True, "x"
        ),
    )
    forged = other.partition(".")[0] + "." + signature
    with pytest.raises(InvalidDownloadLinkError):
        verified_claims(KEY, forged, NOW)
    assert payload  # the original payload is untouched


@pytest.mark.parametrize("token", ["", "abc", "a.b", "e30.x", "%%%.%%%"])
def test_garbage_is_not_a_link(token: str):
    with pytest.raises(InvalidDownloadLinkError):
        unverified_claims(token)


def test_only_images_and_pdf_are_shown_inline():
    assert inline_allowed("application/pdf")
    assert inline_allowed("image/png")
    assert not inline_allowed("image/svg+xml")
    assert not inline_allowed("audio/wav")
    assert not inline_allowed("text/html")
