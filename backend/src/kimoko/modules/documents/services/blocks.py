"""Blocks of a page in construction (API_SPECIFICATION.md §8.3; E4.4; SEC-11).

Every write is a write of the page: same rights, `If-Match` on the page, its new `ETag` returned
(API-03; the database touches the page), journalled as `PAGE_DRAFT_UPDATED`. A file is attached
only if it is `clean`, of the type of the block, and uploaded by the caller (`UploadedFiles`).
The download link of a block file is issued here, after the rights of the page (E3.5, SEC-10).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import ids
from kimoko.core.audit import AuditActor, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError, NotFoundError
from kimoko.core.etag import etag_of
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.domain.blocks import (
    MAX_BLOCKS,
    NewBlock,
    check_content_shape,
    media_type_matches,
    validate_metadata,
)
from kimoko.modules.documents.domain.pages import moved_positions
from kimoko.modules.documents.domain.richtext import plain_text
from kimoko.modules.documents.repositories import blocks
from kimoko.modules.documents.repositories.blocks import BlockRecord
from kimoko.modules.documents.services.common import (
    PageWithdrawals,
    UploadedFiles,
    draft_for_write,
    journal,
    journal_quarantine_read,
    member,
    read_page,
)
from kimoko.modules.documents.services.consents import (
    ConsentView,
    delete_with_draft,
    page_consents,
)
from kimoko.modules.documents.services.examination import CONTENT_CHANGED, reset_validation
from kimoko.modules.documents.services.sources import LinkedView, block_sources
from kimoko.modules.storage.api import (
    DownloadLink,
    FileDownloads,
    FileRecord,
    FileRole,
    ScanState,
    file_records,
    hold_file,
    plaintext_size,
)

__all__ = [
    "BlockFile",
    "BlockOrder",
    "BlockService",
    "BlockView",
    "WrittenBlock",
    "insert_block",
    "read_blocks",
]


@dataclass(frozen=True, slots=True)
class BlockFile:
    id: UUID
    media_type: str
    size_bytes: int  # of the clear text
    sha256: str


@dataclass(frozen=True, slots=True)
class BlockView:
    record: BlockRecord
    file: BlockFile | None
    sources: list[LinkedView]
    consents: list[ConsentView]


@dataclass(frozen=True, slots=True)
class WrittenBlock:
    block: BlockView
    etag: str  # of the page


@dataclass(frozen=True, slots=True)
class BlockOrder:
    items: list[BlockView]
    etag: str


async def read_blocks(uow: UnitOfWork, policy: AccessPolicy, page_id: UUID) -> list[BlockView]:
    """The blocks of a page the caller may see (checked by the caller of this function)."""
    organization_id, _ = member(policy)
    records = await blocks.read_many(uow.session, organization_id, page_id)
    files = await file_records(
        uow, organization_id, [r.file_id for r in records if r.file_id is not None]
    )
    cited = await block_sources(uow, policy, [r.id for r in records])
    agreed = await page_consents(uow, policy, page_id)
    return [
        BlockView(
            r,
            None if r.file_id is None else _block_file(files[r.file_id]),
            cited[r.id],
            [c for c in agreed if c.record.block_id == r.id],
        )
        for r in records
    ]


async def insert_block(
    uow: UnitOfWork,
    policy: AccessPolicy,
    uploads: UploadedFiles,
    page_id: UUID,
    block: NewBlock,
    *,
    default_language: str,
) -> UUID:
    """Validate and add a block at the end of a draft the caller holds the lock of."""
    organization_id, _ = member(policy)
    check_content_shape(
        block.type, has_text=block.text_content is not None, has_file=block.file_id is not None
    )
    validate_metadata(
        caption=block.caption,
        language=block.language,
        sensitivity=block.sensitivity,
        sacred_requested=block.sacred_archive_requested,
    )
    plain = None if block.text_content is None else plain_text(block.text_content)
    if block.file_id is not None:
        await _check_attachable(uow, policy, uploads, block.type, block.file_id)
    block_id = ids.new_id()
    await blocks.insert(
        uow.session,
        block_id=block_id,
        organization_id=organization_id,
        page_id=page_id,
        block_type=block.type,
        text_content=block.text_content,
        text_plain=plain,
        file_id=block.file_id,
        caption=block.caption,
        language=block.language or default_language,
        sensitivity=block.sensitivity,
        sacred_archive_requested=block.sacred_archive_requested,
    )
    return block_id


class BlockService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], uploads: UploadedFiles) -> None:
        self._sessions = sessions
        self._uploads = uploads

    async def add(
        self,
        policy: AccessPolicy,
        page_id: UUID,
        block: NewBlock,
        *,
        if_match: str | None,
        on_commit: CommitHook[WrittenBlock] | None = None,
    ) -> WrittenBlock:
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            page, document, _target = await draft_for_write(uow, policy, page_id, if_match)
            if len(await blocks.positions(uow.session, organization_id, page_id)) >= MAX_BLOCKS:
                raise KimokoError(
                    ErrorCode.VALIDATION_ERROR,
                    field_errors=[FieldError("blocks", "TOO_MANY", "invalid")],
                )
            block_id = await insert_block(
                uow, policy, self._uploads, page_id, block, default_language=document.language
            )
            await _journal(uow, policy, page.document_id, page_id, "block_added", block_id)
            written = await _written(uow, policy, page_id, block_id)
            if on_commit is not None:
                await on_commit(uow, written)
        return written

    async def update(
        self,
        policy: AccessPolicy,
        block_id: UUID,
        *,
        if_match: str | None,
        changes: dict[str, Any],
    ) -> WrittenBlock:
        """`changes`: the fields sent, among `text_content`, `file_id`, `caption`, `language`,
        `sensitivity` and `sacred_archive_requested`. Only `caption` may be `None`."""
        organization_id, _ = member(policy)
        for name, value in changes.items():
            if value is None and name != "caption":
                raise KimokoError(
                    ErrorCode.VALIDATION_ERROR,
                    field_errors=[FieldError(name, "INVALID", "invalid")],
                )
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            page_id = await _page_of(uow, policy, block_id)
            page, _document, _target = await draft_for_write(uow, policy, page_id, if_match)
            current = await _block(uow, organization_id, page_id, block_id)
            changed = {k: v for k, v in changes.items() if getattr(current, k) != v}
            if changed:
                columns = await self._columns(uow, policy, current, changed)
                await blocks.update(uow.session, organization_id, block_id, columns)
                if changed.keys() & {"text_content", "file_id"}:
                    await reset_validation(uow, policy, current, CONTENT_CHANGED)  # H-35
                await _journal(
                    uow, policy, page.document_id, page_id, "block_updated", block_id,
                    fields=sorted(changed),
                )  # fmt: skip
            return await _written(uow, policy, page_id, block_id)

    async def delete(self, policy: AccessPolicy, block_id: UUID, *, if_match: str | None) -> str:
        """Returns the new `ETag` of the page."""
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            page_id = await _page_of(uow, policy, block_id)
            page, _document, _target = await draft_for_write(uow, policy, page_id, if_match)
            await _block(uow, organization_id, page_id, block_id)
            await delete_with_draft(uow, policy, page_id, block_id)  # ADR 0026
            await blocks.delete(uow.session, organization_id, block_id)
            await _journal(uow, policy, page.document_id, page_id, "block_removed", block_id)
            return await _etag(uow, policy, page_id)

    async def reorder(
        self,
        policy: AccessPolicy,
        page_id: UUID,
        block_ids: Sequence[UUID],
        *,
        if_match: str | None,
    ) -> BlockOrder:
        """`block_ids`: every block of the page, in the new order."""
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            page, _document, _target = await draft_for_write(uow, policy, page_id, if_match)
            current = await blocks.positions(uow.session, organization_id, page_id)
            moved = moved_positions(current, block_ids)
            if moved:
                await blocks.set_positions(uow.session, organization_id, moved)
                await _journal(uow, policy, page.document_id, page_id, "blocks_reordered")
            items = await read_blocks(uow, policy, page_id)
            return BlockOrder(items, await _etag(uow, policy, page_id))

    async def download_link(
        self,
        policy: AccessPolicy,
        page_id: UUID,
        file_id: UUID,
        downloads: FileDownloads,
        *,
        withdrawals: PageWithdrawals | None = None,
    ) -> DownloadLink:
        """A 60 s link for a file of a block of a page the caller reads (`document.read`)."""
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            page = await read_page(uow, policy, page_id)
            records = await blocks.read_many(uow.session, organization_id, page_id)
            if file_id not in {r.file_id for r in records}:
                raise NotFoundError()
            if page.state == "withdrawn":
                # Blocks of a withdrawn page are in quarantine (H-02): its two approvers only,
                # each read journalled (E12.4b3); a `404` for anyone else.
                withdrawal = (
                    None
                    if withdrawals is None
                    else await withdrawals.read(uow, policy, organization_id, page_id)
                )
                if withdrawal is None or not withdrawal.quarantine_read:
                    raise NotFoundError()
                await journal_quarantine_read(uow, policy, page, withdrawal, file_id)
            return await downloads.issue(
                uow,
                AuditActor.of(policy.context),
                organization_id,
                file_id,
                filename=str(file_id),
            )

    async def _columns(
        self,
        uow: UnitOfWork,
        policy: AccessPolicy,
        current: BlockRecord,
        changed: dict[str, Any],
    ) -> dict[str, Any]:
        merged = {
            "caption": current.caption,
            "language": current.language,
            "sensitivity": current.sensitivity,
            "sacred_archive_requested": current.sacred_archive_requested,
        } | changed
        check_content_shape(
            current.type,
            has_text="text_content" in changed or current.text_content is not None,
            has_file="file_id" in changed or current.file_id is not None,
        )
        validate_metadata(
            caption=merged["caption"],
            language=merged["language"],
            sensitivity=merged["sensitivity"],
            sacred_requested=merged["sacred_archive_requested"],
        )
        columns = dict(changed)
        if "text_content" in changed:
            columns["text_plain"] = plain_text(changed["text_content"])
        if "file_id" in changed:
            await _check_attachable(uow, policy, self._uploads, current.type, changed["file_id"])
        return columns


async def _page_of(uow: UnitOfWork, policy: AccessPolicy, block_id: UUID) -> UUID:
    organization_id, _ = member(policy)
    page_id = await blocks.page_of(uow.session, organization_id, block_id)
    if page_id is None:
        raise NotFoundError()
    return page_id


async def _block(
    uow: UnitOfWork, organization_id: UUID, page_id: UUID, block_id: UUID
) -> BlockRecord:
    records = await blocks.read_many(uow.session, organization_id, page_id)
    found = next((r for r in records if r.id == block_id), None)
    if found is None:  # deleted between the first read and the lock of the page
        raise NotFoundError()
    return found


async def _etag(uow: UnitOfWork, policy: AccessPolicy, page_id: UUID) -> str:
    page = await read_page(uow, policy, page_id)
    return etag_of(page.id, page.updated_at)


async def _written(
    uow: UnitOfWork, policy: AccessPolicy, page_id: UUID, block_id: UUID
) -> WrittenBlock:
    views = await read_blocks(uow, policy, page_id)
    view = next(v for v in views if v.record.id == block_id)
    return WrittenBlock(view, await _etag(uow, policy, page_id))


async def _journal(
    uow: UnitOfWork,
    policy: AccessPolicy,
    document_id: UUID,
    page_id: UUID,
    change: str,
    block_id: UUID | None = None,
    *,
    fields: list[str] | None = None,
) -> None:
    details: dict[str, Any] = {"document_id": str(document_id), "change": change}
    if block_id is not None:
        details["block_id"] = str(block_id)
    if fields is not None:
        details["fields"] = fields
    await journal(uow, policy, AuditOperation.PAGE_DRAFT_UPDATED, "page", page_id, details)


async def _check_attachable(
    uow: UnitOfWork,
    policy: AccessPolicy,
    uploads: UploadedFiles,
    block_type: str,
    file_id: UUID,
) -> None:
    """An unknown file and someone else's look alike (`UNKNOWN_FILE`)."""
    organization_id, user_id = member(policy)
    record = await hold_file(uow, organization_id, file_id)
    if (
        record is None
        or record.role is not FileRole.BLOCK_FILE
        or not await uploads.uploaded_by(
            uow, organization_id, user_id, file_id, purpose=FileRole.BLOCK_FILE.value
        )
    ):
        raise _file_error("UNKNOWN_FILE")
    if record.scan_state is not ScanState.CLEAN:
        raise KimokoError(ErrorCode.FILE_NOT_CLEAN)  # INV-11
    if not media_type_matches(block_type, record.media_type):
        raise _file_error("MEDIA_TYPE_MISMATCH")


def _file_error(code: str) -> KimokoError:
    return KimokoError(
        ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("file_id", code, "invalid")]
    )


def _block_file(record: FileRecord) -> BlockFile:
    size = record.size_bytes
    if record.encryption == "org_dek":  # the record holds the size of the encrypted object
        size = plaintext_size(size)
    return BlockFile(record.id, record.media_type, size, record.sha256)
