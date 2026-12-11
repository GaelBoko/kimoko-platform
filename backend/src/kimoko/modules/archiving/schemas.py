"""HTTP schemas of `archiving` (API_SPECIFICATION.md §9.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from kimoko.modules.archiving.domain.bulk import MAX_PAGES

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


class SignatoryOut(BaseModel):
    id: UUID
    display_name: str
    orcid: str | None


class SealOut(BaseModel):
    sealed_hash: str
    sealed_hash_short: str
    archived_at: datetime
    archived_by: SignatoryOut
    manifest_version: int


class CitationOut(BaseModel):
    text: str
    public_identifier: str | None  # none until the page is published (H-18)


class PageSealOut(BaseModel):
    page_id: UUID
    state: Literal["archived"]
    number: int
    seal: SealOut
    citation: CitationOut
    document_state: Literal["in_construction", "archived", "sealed"]
