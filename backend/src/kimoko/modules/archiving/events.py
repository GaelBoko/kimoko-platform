"""Domain events of `archiving` (DOMAIN_MODEL.md §11): identifiers only, never content."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

from kimoko.core.events import DomainEvent


@dataclass(frozen=True, slots=True, kw_only=True)
class PageArchived(DomainEvent):
    """A page is sealed: search, recognised text and derived files react to it (E6, E8, E9)."""

    event_type: ClassVar[str] = "PageArchived"
    aggregate_type: ClassVar[str] = "page"
    aggregate_field: ClassVar[str] = "page_id"

    page_id: UUID
    document_id: UUID
    number: int
    sealed_hash: str
