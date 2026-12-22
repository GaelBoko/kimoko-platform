"""Domain events of `publication` (DOMAIN_MODEL.md §11): identifiers only, never content."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

from kimoko.core.events import DomainEvent


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationRequestSubmitted(DomainEvent):
    """The author sent the request to authorisation (E10.2a, `draft → awaiting_authorization`)."""

    event_type: ClassVar[str] = "PublicationRequestSubmitted"
    aggregate_type: ClassVar[str] = "publication_request"
    aggregate_field: ClassVar[str] = "request_id"

    request_id: UUID
    document_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationRequestCancelled(DomainEvent):
    """The request was given up before any authorisation (E10.2a, `→ cancelled`)."""

    event_type: ClassVar[str] = "PublicationRequestCancelled"
    aggregate_type: ClassVar[str] = "publication_request"
    aggregate_field: ClassVar[str] = "request_id"

    request_id: UUID
    document_id: UUID
