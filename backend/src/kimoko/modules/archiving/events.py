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


@dataclass(frozen=True, slots=True, kw_only=True)
class SealVerificationRequested(DomainEvent):
    """`POST /pages/{id}/seal:verify` (E5.8): recompute the digests of the page."""

    event_type: ClassVar[str] = "SealVerificationRequested"
    aggregate_type: ClassVar[str] = "page"
    aggregate_field: ClassVar[str] = "page_id"

    page_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportUploaded(DomainEvent):
    """The file of an import is clean and the import is `converting` (E7.2c, emitted by E7.3 in
    the transaction of the transition `scanning → converting`): `ingestion.convert_import` reacts.
    `original_format` is the verified media type of the original."""

    event_type: ClassVar[str] = "ImportUploaded"
    aggregate_type: ClassVar[str] = "imported_file"
    aggregate_field: ClassVar[str] = "imported_file_id"

    imported_file_id: UUID
    document_id: UUID
    original_file_id: UUID
    original_format: str
