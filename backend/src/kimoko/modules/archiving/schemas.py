"""HTTP schemas of `archiving` (API_SPECIFICATION.md §9.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from kimoko.modules.archiving.domain.bulk import MAX_PAGES
from kimoko.modules.documents.api import CitationOut, SealOut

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
