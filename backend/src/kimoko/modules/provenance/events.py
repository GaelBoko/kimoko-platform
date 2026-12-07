"""Domain events of `provenance` (DOMAIN_MODEL.md §11): identifiers only."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

from kimoko.core.events import DomainEvent


@dataclass(frozen=True, slots=True, kw_only=True)
class ConsentRevoked(DomainEvent):
    """Publication withdraws what the consent covered (E12); the page is not modified."""

    event_type: ClassVar[str] = "ConsentRevoked"
    aggregate_type: ClassVar[str] = "consent"
    aggregate_field: ClassVar[str] = "consent_id"

    consent_id: UUID
    page_id: UUID
    block_id: UUID | None
