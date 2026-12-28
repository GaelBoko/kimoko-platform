"""The documents side of archiving a page (E5.4b; INV-1, INV-2, DB-22).

Called by `archiving` once it holds the draft it read with the rights of the page
(`read_draft_snapshot`): these functions check no right of their own. The counter of the document
moves first and the page takes `counter - 1`; the triggers `trg_document_next_number` and
`trg_a_page_immutable` check both.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.documents.repositories import blocks, documents, pages

__all__ = ["mark_page_archived", "mark_page_withdrawn", "reserve_page_number"]


async def reserve_page_number(uow: UnitOfWork, organization_id: UUID, document_id: UUID) -> int:
    """Lock the document and return the number the page being archived takes (INV-2)."""
    return await pages.lock_next_number(uow.session, organization_id, document_id)


async def mark_page_archived(
    uow: UnitOfWork,
    organization_id: UUID,
    document_id: UUID,
    page_id: UUID,
    *,
    number: int,
    archived_by: UUID,
    archived_at: datetime,
    sealed_hash: str,
    archival_file_id: UUID,
    block_files: Mapping[UUID, UUID],
) -> str:
    """Point each block at its archived file (`block_files`: block -> file), then move the page
    from `draft` to `archived` under `number`. Raises `PAGE_SEALED` if it is no longer a draft.
    Returns the state of the document, which follows its pages (R8)."""
    session = uow.session
    for block_id, file_id in block_files.items():
        await blocks.set_file(session, organization_id, page_id, block_id, file_id)
    done = await pages.mark_archived(
        session,
        organization_id,
        page_id,
        number=number,
        archived_by=archived_by,
        archived_at=archived_at,
        sealed_hash=sealed_hash,
        archival_file_id=archival_file_id,
    )
    if not done:
        raise KimokoError(ErrorCode.PAGE_SEALED)
    return await documents.state_of(session, organization_id, document_id)


async def mark_page_withdrawn(uow: UnitOfWork, organization_id: UUID, page_id: UUID) -> UUID:
    """Move an archived page to `withdrawn` (H-02, E12.4b), under the approved request that
    `archiving` holds, and return its document; `409 PAGE_NOT_ARCHIVED` if it is no longer
    archived. No right is checked here: the approvals are the decision."""
    document_id = await pages.mark_withdrawn(uow.session, organization_id, page_id)
    if document_id is None:
        raise KimokoError(ErrorCode.PAGE_NOT_ARCHIVED)
    return document_id
