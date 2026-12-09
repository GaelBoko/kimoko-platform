"""Read access to a draft for `archiving` (E5.3): the draft as a person sees it, with its blocks,
sources and consents, after the rights of the page (`document.read`, `draft_visibility`: `404`)
and `page.archive` (`403`). Nothing is written. A page that is no longer a draft is `PAGE_SEALED`,
a sealed document `DOCUMENT_SEALED` (INV-1, INV-10)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.repositories import pages
from kimoko.modules.documents.repositories.documents import DocumentRecord
from kimoko.modules.documents.repositories.pages import PageRecord
from kimoko.modules.documents.services.blocks import BlockView, read_blocks
from kimoko.modules.documents.services.common import load_target, read_document, read_page
from kimoko.modules.documents.services.consents import ConsentView, page_consents
from kimoko.modules.storage.api import FileRecord, file_records

__all__ = ["DraftSnapshot", "read_draft_snapshot"]


@dataclass(frozen=True, slots=True)
class DraftSnapshot:
    page: PageRecord
    document: DocumentRecord
    blocks: list[BlockView]
    page_consents: list[ConsentView]  # consents of the page itself, not of a block
    files: dict[UUID, FileRecord]  # records of the block files, by id
    next_number: int
    corrects_page_number: int | None = None  # the page an erratum corrects


async def read_draft_snapshot(
    uow: UnitOfWork, policy: AccessPolicy, page_id: UUID, *, lock: bool = False
) -> DraftSnapshot:
    """`lock`: the document then the page are locked, in the order of the edits (E4.3), so that
    no edit slips in between this read and the commit of the archiving (E5.4c)."""
    page = await read_page(uow, policy, page_id)
    document = await read_document(uow, policy, page.document_id, lock=lock)
    if lock:
        page = await read_page(uow, policy, page_id, lock=True)
    policy.require(Permission.PAGE_ARCHIVE, await load_target(uow, document))
    if document.state == "sealed":
        raise KimokoError(ErrorCode.DOCUMENT_SEALED)
    if page.state != "draft":
        raise KimokoError(ErrorCode.PAGE_SEALED)
    blocks = await read_blocks(uow, policy, page_id)
    agreed = await page_consents(uow, policy, page_id)
    wanted = [b.record.file_id for b in blocks if b.record.file_id is not None]
    corrected = (
        None
        if page.corrects_page_id is None
        else await pages.number_of(uow.session, document.organization_id, page.corrects_page_id)
    )
    return DraftSnapshot(
        page,
        document,
        blocks,
        [c for c in agreed if c.record.block_id is None],
        await file_records(uow, document.organization_id, wanted),
        await pages.next_number(uow.session, document.organization_id, document.id),
        corrected,
    )
