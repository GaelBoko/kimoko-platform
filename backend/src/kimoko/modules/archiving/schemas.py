"""HTTP schemas of `archiving` (API_SPECIFICATION.md §9.1)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from kimoko.modules.archiving.domain.bulk import MAX_PAGES
from kimoko.modules.documents.api import CitationOut, PageDateModel, SealOut, SensitivityOut

CheckOutcomeOut = Literal["passed", "failed", "uncertain", "error", "skipped"]


class CheckOut(BaseModel):
    code: str
    outcome: CheckOutcomeOut
    message: str | None = None
    block_ids: list[UUID] | None = None


class PreviewFileOut(BaseModel):
    pdf_url: str
    expires_at: datetime
    sha256: str
    page_count: int


class ArchivePreviewOut(BaseModel):
    page_id: UUID
    next_number: int
    checks: list[CheckOut]
    can_archive: bool
    preview: PreviewFileOut | None
    archive_token: str | None
    token_expires_at: datetime | None
    warning_text: str


class ArchiveIn(BaseModel):
    archive_token: str = Field(min_length=1, max_length=4096)
    confirm: bool = False  # absent or false: `422 ARCHIVE_CONFIRMATION_REQUIRED`


class BulkItemIn(BaseModel):
    page_id: UUID
    archive_token: str = Field(min_length=1, max_length=4096)


class BulkArchiveIn(BaseModel):
    items: list[BulkItemIn] = Field(min_length=1, max_length=MAX_PAGES)  # API-13
    confirm: bool = False


class BulkErrorOut(BaseModel):
    code: str
    title: str


class BulkResultOut(BaseModel):
    page_id: UUID
    outcome: Literal["archived", "failed", "not_attempted"]
    number: int | None = None  # `archived` only
    sealed_hash: str | None = None  # `archived` only
    error: BulkErrorOut | None = None  # `failed` only


class BulkArchiveOut(BaseModel):
    results: list[BulkResultOut]


class PageSealOut(BaseModel):
    page_id: UUID
    state: Literal["archived"]
    number: int
    seal: SealOut
    citation: CitationOut
    document_state: Literal["in_construction", "archived", "sealed"]


class SealVerificationAcceptedOut(BaseModel):
    page_id: UUID
    requested_at: datetime  # the result is the one of `GET .../seal` checked after this instant


class IntegrityOut(BaseModel):
    outcome: Literal["ok", "failed", "error", "never_checked"]  # only `ok` is a success
    checked_at: datetime | None


class SealRecordOut(BaseModel):
    page_id: UUID
    sealed_hash: str
    manifest_version: int
    manifest: dict[str, Any] | None  # `null` when the stored object is not the sealed one
    integrity: IntegrityOut


# --- Import (E7.3a, API-10; API_SPECIFICATION.md §9.8) ---------------------------------------


class NewDocumentIn(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=5000)


class ImportCreateIn(BaseModel):
    """Either `document` (a new document of origin `import`) or `document_id` (added to the end of
    a document that is not sealed, R13): exactly one."""

    file_id: UUID
    document: NewDocumentIn | None = None
    document_id: UUID | None = None


ImportStateOut = Literal[
    "uploaded", "scanning", "converting", "awaiting_review", "accepting", "accepted",
    "rejected", "failed",
]  # fmt: skip


class DocumentSealIn(BaseModel):
    """The confirmation is typed: « SCELLER » and the slug of the document (R9, DOM-09)."""

    confirmation: str


class SealedByOut(BaseModel):
    id: UUID
    display_name: str


class DocumentSealOut(BaseModel):
    id: UUID
    state: Literal["sealed"]
    sealed_at: datetime
    sealed_by: SealedByOut
    page_count: int


class ImportAcceptIn(BaseModel):
    """`unsourced_accepted`: « Non sourcé » is accepted for every page of the import (DOM-10)."""

    unsourced_accepted: bool = False


class ImportAcceptedOut(BaseModel):
    id: UUID
    state: ImportStateOut
    pages_to_archive: int


class ImportOut(BaseModel):
    id: UUID
    document_id: UUID
    state: ImportStateOut
    original_format: str
    page_count: int | None
    archived_pages: int
    error_code: str | None
    conversion_engine: str | None
    rendition_file_id: UUID | None
    unsourced_accepted: bool
    created_at: datetime


class ImportPageOut(BaseModel):
    index: int
    title: str
    title_is_default: bool
    date_start: date | None
    date_end: date | None
    date_precision: str
    sensitivity: str
    author_id: UUID
    reviewed: bool
    rendition_file_id: UUID
    preview_file_id: UUID
    created_page_id: UUID | None
    etag: str = Field(description="À renvoyer en `If-Match` du `PATCH` de cette page.")


class ImportPagePatch(BaseModel):
    """Champs envoyés seulement (E7.3b, API-10). `title: null` rend le titre par défaut, `date:
    null` rend la page non datée ; `sacred` est refusé (INV-12)."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=500)
    date: PageDateModel | None = None
    sensitivity: SensitivityOut | None = None


class ImportPagesOut(BaseModel):
    items: list[ImportPageOut]


class ImportFileLinkOut(BaseModel):
    url: str
    expires_at: datetime


# E12.4a: exceptional withdrawal of an archived page (H-02, API_SPECIFICATION.md §9.13).
WithdrawalReasonIn = Literal["legal_obligation", "personal_data", "sacred_knowledge"]
WithdrawalStateOut = Literal["awaiting_approvals", "approved", "executed", "cancelled"]


class WithdrawalRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason_code: WithdrawalReasonIn
    reason_text: str = Field(max_length=4000)  # 10-2000 once trimmed: `422 VALIDATION_ERROR`
    public_notice: str = Field(max_length=1000)  # 10-500 once trimmed
    crypto_shred: bool = False  # only for `legal_obligation` and `personal_data` (DB-15)


class WithdrawalApprovalOut(BaseModel):
    id: UUID
    at: datetime


class WithdrawalApprovalsOut(BaseModel):
    org_admin: WithdrawalApprovalOut | None = None
    archivist: WithdrawalApprovalOut | None = None


class WithdrawalCanOut(BaseModel):
    approve: bool = False
    cancel: bool = False


class WithdrawalOut(BaseModel):
    """A withdrawal request: never the content of the page (SEC, canary)."""

    id: UUID
    page_id: UUID
    state: WithdrawalStateOut
    reason_code: WithdrawalReasonIn
    reason_text: str | None = None
    public_notice: str | None = None
    crypto_shred: bool = False
    requested_by: UUID | None = None
    requested_at: datetime | None = None
    approvals: WithdrawalApprovalsOut
    executed_at: datetime | None = None
    cancelled_at: datetime | None = None
    can: WithdrawalCanOut | None = None


class WithdrawalListOut(BaseModel):
    items: list[WithdrawalOut]
    next_cursor: str | None = None


ExportStateOut = Literal["requested", "building", "ready", "failed", "expired", "revoked"]


class ExportLinkOut(BaseModel):
    url: str
    expires_at: datetime


class ExportOut(BaseModel):
    """An export, for its requester (E13.4b)."""

    id: UUID
    document_id: UUID
    state: ExportStateOut
    requested_at: datetime
    ready_at: datetime | None = None
    expires_at: datetime | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    error_code: str | None = None
    download: ExportLinkOut | None = None
