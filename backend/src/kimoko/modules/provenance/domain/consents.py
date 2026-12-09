"""Consents (DOMAIN_MODEL.md §6.8, §8.3; H-11, CARE). Pure: no I/O.

A consent is recorded, then only revoked. It is valid on a day if it is not revoked and not
expired; whether its scope covers a use is the question of the caller (archiving, publication).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.provenance.domain.sources import invalid_field

CONSENT_TYPES = ("image_rights", "personal_data", "community_fpic", "author_rights", "other")
CONSENT_SCOPES = ("archive_only", "archive_and_publish", "educational_use")
SUBJECT_KINDS = ("person", "community")
MAX_SUBJECT_LABEL = 500
MAX_LOCAL_CONTEXTS = 200


@dataclass(frozen=True, slots=True)
class NewConsent:
    subject_kind: str
    subject_label: str  # a protected datum: stored encrypted, never journalled
    consent_type: str
    scope: str
    proof_file_id: UUID | None = None
    given_at: date | None = None
    expires_at: date | None = None
    local_contexts_label: str | None = None


def validate_consent(consent: NewConsent) -> None:
    if consent.consent_type not in CONSENT_TYPES:
        raise invalid_field("consent_type")
    if consent.scope not in CONSENT_SCOPES:
        raise invalid_field("scope")
    if consent.subject_kind not in SUBJECT_KINDS:
        raise invalid_field("subject_kind")
    label = consent.subject_label.strip()
    if not label or len(label) > MAX_SUBJECT_LABEL:
        raise invalid_field("subject_label")
    if consent.consent_type == "community_fpic":
        if consent.subject_kind != "community":
            raise invalid_field("subject_kind")
        if consent.proof_file_id is None:
            raise KimokoError(ErrorCode.CONSENT_PROOF_REQUIRED)
    if consent.given_at and consent.expires_at and consent.expires_at < consent.given_at:
        raise invalid_field("expires_at")
    contexts = consent.local_contexts_label
    if contexts is not None and len(contexts) > MAX_LOCAL_CONTEXTS:
        raise invalid_field("local_contexts_label", "TOO_LONG")


def is_valid(revoked_at: datetime | None, expires_at: date | None, today: date) -> bool:
    return revoked_at is None and (expires_at is None or expires_at >= today)
