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


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportAccepted(DomainEvent):
    """The author accepted the review and the import is `accepting` (E7.3c, API-15): the pages are
    archived one by one by `archiving.on_import_accepted`, each in its own transaction (R12)."""

    event_type: ClassVar[str] = "ImportAccepted"
    aggregate_type: ClassVar[str] = "imported_file"
    aggregate_field: ClassVar[str] = "imported_file_id"

    imported_file_id: UUID
    document_id: UUID
    page_count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentSealed(DomainEvent):
    """A document is closed for good (E8.1, R9, INV-10): publications of the document stop
    waiting for future pages (E10)."""

    event_type: ClassVar[str] = "DocumentSealed"
    aggregate_type: ClassVar[str] = "document"
    aggregate_field: ClassVar[str] = "document_id"

    document_id: UUID
    page_count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class PageWithdrawn(DomainEvent):
    """A withdrawal is executed (H-02, E12.4b; DOMAIN_MODEL.md §11): the publisher puts the notice
    in place of the public page, `storage` erases the key of the page when `crypto_shred` (E12.4c).
    The private search already reads archived pages only."""

    event_type: ClassVar[str] = "PageWithdrawn"
    aggregate_type: ClassVar[str] = "page"
    aggregate_field: ClassVar[str] = "page_id"

    page_id: UUID
    document_id: UUID
    withdrawal_id: UUID
    reason_code: str
    crypto_shred: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ExportRequested(DomainEvent):
    """`POST /documents/{id}/exports` (E13.4b, ADR 0093): `archiving.on_export_requested` builds
    the package."""

    event_type: ClassVar[str] = "ExportRequested"
    aggregate_type: ClassVar[str] = "document_export"
    aggregate_field: ClassVar[str] = "export_id"

    export_id: UUID
    document_id: UUID
    # The requester had a second factor when the right was checked (SEC-01): the worker checks the
    # right again, and an archivist only holds it with one.
    second_factor: bool
