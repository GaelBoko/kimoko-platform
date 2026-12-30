"""Shared by the services of `documents`: the active member, the rights-checked reads of a
document and of a page, the preconditions of a write on a draft, and the journal.

Order of the checks: the document and the page are read with the rights in the query (`404`), then
`page.draft.write` (`403`), then `If-Match` (API-03), then the state (`PAGE_SEALED`). Writes lock
the document first, then the page.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.etag import check_if_match, etag_of
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.policies import DocumentTarget
from kimoko.modules.documents.repositories import documents, pages
from kimoko.modules.documents.repositories.documents import DocumentRecord
from kimoko.modules.documents.repositories.pages import PageRecord


class UploadedFiles(Protocol):
    """Port filled by `ingestion` (a higher layer): did this user upload this file for this
    purpose?"""

    async def uploaded_by(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        user_id: UUID,
        file_id: UUID,
        *,
        purpose: str,
    ) -> bool: ...


@dataclass(frozen=True, slots=True)
class PageSeal:
    """The seal of an archived page, with the person who sealed it as they are shown."""

    sealed_hash: str
    sealed_at: datetime
    signatory_id: UUID
    signatory_name: str
    signatory_orcid: str | None
    manifest_version: int


class PageSeals(Protocol):
    """Port filled by `archiving` (a higher layer). The caller checked the right to read."""

    async def read(
        self, uow: UnitOfWork, organization_id: UUID, page_id: UUID
    ) -> PageSeal | None: ...


@dataclass(frozen=True, slots=True)
class PageWithdrawal:
    """The executed withdrawal of a page (H-02): its public notice, and whether the caller is one
    of the two approvers who may read the page in quarantine (`page.quarantine.read`). Once the
    key of the page is erased (E12.4c, ADR 0091), nobody reads it any more: `content_erased`."""

    withdrawal_id: UUID
    withdrawn_at: datetime
    public_notice: str
    quarantine_read: bool
    content_erased: bool = False


class PageWithdrawals(Protocol):
    """Port filled by `archiving` (a higher layer; E12.4b3). The caller already reads the page;
    the port decides `page.quarantine.read` itself."""

    async def read(
        self, uow: UnitOfWork, policy: AccessPolicy, organization_id: UUID, page_id: UUID
    ) -> PageWithdrawal | None: ...


async def journal_quarantine_read(
    uow: UnitOfWork,
    policy: AccessPolicy,
    page: PageRecord,
    withdrawal: PageWithdrawal,
    file_id: UUID | None = None,
) -> None:
    """A read of a page in quarantine (SECURITY_MODEL.md §9: a journalled read), identifiers
    only (INV-6), in the transaction of the read."""
    details: dict[str, Any] = {
        "withdrawal_id": str(withdrawal.withdrawal_id),
        "document_id": str(page.document_id),
    }
    if file_id is not None:
        details["file_id"] = str(file_id)
    await journal(uow, policy, AuditOperation.PAGE_QUARANTINE_READ, "page", page.id, details)


def member(policy: AccessPolicy) -> tuple[UUID, UUID]:
    context = policy.context
    if context.organization_id is None or context.user_id is None:
        raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
    return context.organization_id, context.user_id


async def load_target(uow: UnitOfWork, record: DocumentRecord) -> DocumentTarget:
    return DocumentTarget(
        organization_id=record.organization_id,
        author_id=record.author_id,
        is_institutional=record.is_institutional,
        internal_visibility=record.internal_visibility,
        state=record.state,
        guest_ids=await documents.guest_ids(uow.session, record.id),
    )


async def read_document(
    uow: UnitOfWork, policy: AccessPolicy, document_id: UUID, *, lock: bool = False
) -> DocumentRecord:
    organization_id, _ = member(policy)
    record = await documents.read(uow.session, policy, document_id, organization_id, lock=lock)
    if record is None:
        raise NotFoundError()
    return record


async def read_page(
    uow: UnitOfWork, policy: AccessPolicy, page_id: UUID, *, lock: bool = False
) -> PageRecord:
    organization_id, _ = member(policy)
    record = await pages.read(uow.session, policy, organization_id, page_id, lock=lock)
    if record is None:
        raise NotFoundError()
    return record


async def draft_for_write(
    uow: UnitOfWork, policy: AccessPolicy, page_id: UUID, if_match: str | None
) -> tuple[PageRecord, DocumentRecord, DocumentTarget]:
    found = await read_page(uow, policy, page_id)
    document = await read_document(uow, policy, found.document_id, lock=True)
    record = await read_page(uow, policy, page_id, lock=True)
    target = await load_target(uow, document)
    policy.require(Permission.PAGE_DRAFT_WRITE, target)
    check_if_match(if_match, etag_of(record.id, record.updated_at))
    if record.state != "draft":
        raise KimokoError(ErrorCode.PAGE_SEALED)  # INV-1
    return record, document, target


async def journal(
    uow: UnitOfWork,
    policy: AccessPolicy,
    operation: AuditOperation,
    object_type: str,
    object_id: UUID,
    details: dict[str, Any],
) -> None:
    """Identifiers and field names only, in the transaction of the operation (INV-6)."""
    await AuditLog().append(
        uow, AuditActor.of(policy.context), operation, object_type, object_id, details
    )
