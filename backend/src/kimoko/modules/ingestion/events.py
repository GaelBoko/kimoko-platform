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


@dataclass(frozen=True, kw_only=True, slots=True)
class UploadVerified(DomainEvent):
    """Size, hash and real type are right and the file is stored encrypted (E3.3c): the
    antivirus scan (`ingestion.scan_upload`, E3.4) follows."""

    event_type = "UploadVerified"
    aggregate_type = "upload"
    aggregate_field = "upload_id"

    upload_id: UUID


@dataclass(frozen=True, kw_only=True, slots=True)
class PageTextUpdated(DomainEvent):
    """A new current recognised text exists for a block of an archived page (E6.1; DOMAIN_MODEL
    §11): the private search index follows. Identifiers and the engine only, never the text."""

    event_type = "PageTextUpdated"
    aggregate_type = "page"
    aggregate_field = "page_id"

    page_id: UUID
    block_id: UUID
    engine: str
    engine_version: str


@dataclass(frozen=True, kw_only=True, slots=True)
class PageRecognitionRequested(DomainEvent):
    """A command asks for the recognised text of an archived page to be made again (E6.4): a new
    engine, or a new version of one, reads the page; `ingestion.rerun_ocr` follows. The page is
    not touched. Identifiers only."""

    event_type = "PageRecognitionRequested"
    aggregate_type = "page"
    aggregate_field = "page_id"

    page_id: UUID


@dataclass(frozen=True, kw_only=True, slots=True)
class ImportConverted(DomainEvent):
    """An import is converted into pages (E7.2c; ADR 0049): `archiving` records the previews and
    moves the import to `awaiting_review`. Identifiers, counts and tool versions, never content.
    `page_rendition_file_ids[i]` and `page_preview_file_ids[i]` are the files of page `i + 1`."""

    event_type = "ImportConverted"
    aggregate_type = "imported_file"
    aggregate_field = "imported_file_id"

    imported_file_id: UUID
    page_count: int
    conversion_engine: str
    rendition_file_id: UUID
    page_rendition_file_ids: tuple[UUID, ...]
    page_preview_file_ids: tuple[UUID, ...]


@dataclass(frozen=True, kw_only=True, slots=True)
class ImportConversionFailed(DomainEvent):
    """An import cannot be converted (E7.2c): `archiving` moves it to `failed`. `error_code` is one
    of `ConversionError`'s stable codes (or `original_unavailable`), never a text of the file."""

    event_type = "ImportConversionFailed"
    aggregate_type = "imported_file"
    aggregate_field = "imported_file_id"

    imported_file_id: UUID
    error_code: str
