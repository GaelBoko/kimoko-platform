"""Domain events emitted by module `admin` (ARCHITECTURE.md §11; identifiers only)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True, slots=True)
class AuditVerificationRequested(DomainEvent):
    """`POST /audit:verify` or `/platform/audit:verify` (E2.2b): verify the chain of the scope
    of the event and complete the report `verification_id`."""

    event_type = "AuditVerificationRequested"
    aggregate_type = "audit_verification"
    aggregate_field = "verification_id"

    verification_id: UUID
