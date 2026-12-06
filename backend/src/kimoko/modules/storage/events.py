"""Domain events emitted by module `storage` (ARCHITECTURE.md §11; identifiers only)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True, slots=True)
class FixityFailed(DomainEvent):
    """A stored object is missing, unreadable or no longer has its recorded SHA-256 (E3.6)."""

    event_type = "FixityFailed"
    aggregate_type = "file_object"
    aggregate_field = "file_object_id"

    file_object_id: UUID
    copy_location: str
