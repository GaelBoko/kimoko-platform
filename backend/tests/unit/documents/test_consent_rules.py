"""Rules of a consent (E4.5c; H-11, DOMAIN_MODEL §6.8)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.provenance.api import NewConsent, is_valid, validate_consent

PROOF = UUID(int=1)
TODAY = date(2026, 12, 7)


def _consent(**fields: Any) -> NewConsent:  # Any: any field of the dataclass
    base = {
        "subject_kind": "person",
        "subject_label": "Personne fictive",
        "consent_type": "image_rights",
        "scope": "archive_only",
    }
    return NewConsent(**(base | fields))


def test_a_community_consent_needs_a_community_and_a_proof():
    validate_consent(
        _consent(subject_kind="community", consent_type="community_fpic", proof_file_id=PROOF)
    )
    with pytest.raises(KimokoError) as refused:
        validate_consent(_consent(subject_kind="community", consent_type="community_fpic"))
    assert refused.value.code is ErrorCode.CONSENT_PROOF_REQUIRED
    with pytest.raises(KimokoError):
        validate_consent(_consent(consent_type="community_fpic", proof_file_id=PROOF))


@pytest.mark.parametrize(
    "fields",
    [
        {"subject_label": "  "},
        {"subject_label": "x" * 501},
        {"scope": "everything"},
        {"consent_type": "verbal"},
        {"subject_kind": "group"},
        {"given_at": TODAY, "expires_at": date(2026, 1, 1)},
        {"local_contexts_label": "x" * 201},
    ],
)
def test_an_invalid_consent_is_refused(fields: dict[str, Any]):
    with pytest.raises(KimokoError):
        validate_consent(_consent(**fields))


def test_validity_ends_with_revocation_or_expiry():
    assert is_valid(None, None, TODAY)
    assert is_valid(None, TODAY, TODAY)
    assert not is_valid(None, date(2026, 12, 6), TODAY)
    assert not is_valid(datetime(2026, 12, 1, tzinfo=UTC), None, TODAY)
