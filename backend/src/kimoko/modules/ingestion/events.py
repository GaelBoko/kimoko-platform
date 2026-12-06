"""Domain events emitted by module `ingestion` (ARCHITECTURE.md §11; identifiers only)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True, slots=True)
class UploadCompleted(DomainEvent):
    """`POST /uploads/{id}/complete` (E3.3b): the browser's parts are assembled in `working`;
    the verification of the upload (`ingestion`, E3.3c) follows."""

    event_type = "UploadCompleted"
    aggregate_type = "upload"
    aggregate_field = "upload_id"

    upload_id: UUID
