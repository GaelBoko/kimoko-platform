"""The documents side of the verification of a seal (E5.8): who may ask, and what the database
holds of an archived page."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.policies import DocumentTarget
from kimoko.modules.documents.repositories import blocks, pages
from kimoko.modules.documents.services.common import load_target, read_document, read_page

__all__ = [
    "SealedBlock",
    "SealedContent",
    "WithdrawalSubject",
    "list_archived_page_ids",
    "read_sealed_content",
    "read_withdrawal_subject",
    "require_archived_page",
]


@dataclass(frozen=True, slots=True)
class WithdrawalSubject:
    """An archived page asked to be withdrawn (H-02, E12.4a): what the rule and the request
    need, never its content."""

    page_id: UUID
    document_id: UUID
    number: int | None
    state: str
    target: DocumentTarget


@dataclass(frozen=True, slots=True)
class SealedBlock:
    id: UUID
    position: int
    type: str
    text_content: dict[str, Any] | None
    text_plain: str | None
    file_id: UUID | None


@dataclass(frozen=True, slots=True)
class SealedContent:
    sealed_hash: str
    archival_file_id: UUID
    blocks: tuple[SealedBlock, ...]


async def require_archived_page(
    uow: UnitOfWork, policy: AccessPolicy, page_id: UUID, *, withdrawn_is_missing: bool = False
) -> None:
    """`404` unless the caller reads the page (`document.read`), then `409 PAGE_NOT_ARCHIVED`
    for a draft or a withdrawn page; with `withdrawn_is_missing`, a withdrawn page is a `404`
    too (its content is in quarantine, H-02)."""
    record = await read_page(uow, policy, page_id)
    if withdrawn_is_missing and record.state == "withdrawn":
        raise NotFoundError()
    if record.state != "archived":
        raise KimokoError(ErrorCode.PAGE_NOT_ARCHIVED)


async def read_withdrawal_subject(
    uow: UnitOfWork, policy: AccessPolicy, page_id: UUID, *, lock: bool = False
) -> WithdrawalSubject:
    """`404` unless the caller reads the page (`document.read`); with `lock`, the document then
    the page are locked (`FOR UPDATE`), as when a page is archived. The state is the caller's to
    judge; `page.withdraw.request` is decided on `target`."""
    found = await read_page(uow, policy, page_id)
    document = await read_document(uow, policy, found.document_id, lock=lock)
    record = await read_page(uow, policy, page_id, lock=True) if lock else found
    target = await load_target(uow, document)
    return WithdrawalSubject(record.id, record.document_id, record.number, record.state, target)


async def list_archived_page_ids(
    uow: UnitOfWork,
    organization_id: UUID,
    *,
    document_id: UUID | None = None,
    page_id: UUID | None = None,
    after: UUID | None = None,
    limit: int = 100,
) -> list[UUID]:
    """The archived pages of an organisation (drafts and withdrawn pages are not listed), a batch
    at a time. Identifiers only: for a command that asks a task to act on each page."""
    return await pages.archived_ids(
        uow.session,
        organization_id,
        document_id=document_id,
        page_id=page_id,
        after=after,
        limit=limit,
    )


async def read_sealed_content(
    uow: UnitOfWork, organization_id: UUID, page_id: UUID
) -> SealedContent | None:
    """`None` if the page is not archived. No right of its own: the caller checked it, or is the
    task running the verification somebody with that right asked for."""
    columns = await pages.seal_columns(uow.session, organization_id, page_id)
    if columns is None:
        return None
    _, sealed_hash, archival_file_id = columns
    found = await blocks.read_many(uow.session, organization_id, page_id)
    return SealedContent(
        sealed_hash,
        archival_file_id,
        tuple(
            SealedBlock(b.id, b.position, b.type, b.text_content, b.text_plain, b.file_id)
            for b in found
        ),
    )
