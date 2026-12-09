"""HTTP schemas of `archiving` (API_SPECIFICATION.md §9.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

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
