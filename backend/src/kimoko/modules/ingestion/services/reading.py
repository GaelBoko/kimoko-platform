"""Reading the recognised text and the derived files of an archived page (E6.5, ADR 0046).

The right is `document.read` on the page (`documents.require_archived_page`: another organisation
or a page the caller cannot read is a `404`, a draft a `409`, a withdrawn page a `404`, H-02).
Nothing is decrypted here: the text is in the database, the files are reached through short signed
links asked one by one. Reading is not journaled: these are derived data, not originals (the
original is journaled by `FileDownloads`, `FILE_ACCESSED`).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditActor
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.api import read_sealed_content, require_archived_page
from kimoko.modules.ingestion.repositories import block_derivative, page_text
from kimoko.modules.storage.api import DownloadLink, FileDownloads, file_records

__all__ = ["BlockText", "DerivedFile", "PageText", "RecognisedText", "TextReader"]


@dataclass(frozen=True, slots=True)
class RecognisedText:
    engine: str
    engine_version: str
    quality_score: float | None
    plain_text: str
    layout_file_id: UUID | None


@dataclass(frozen=True, slots=True)
class DerivedFile:
    file_id: UUID
    kind: str
    media_type: str
    size_bytes: int
    engine: str
    engine_version: str


@dataclass(frozen=True, slots=True)
class BlockText:
    block_id: UUID
    position: int
    type: str
    text: RecognisedText | None  # None: not made yet, or nothing to read
    derivatives: tuple[DerivedFile, ...]


@dataclass(frozen=True, slots=True)
class PageText:
    page_id: UUID
    blocks: tuple[BlockText, ...]


class TextReader:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def read(self, policy: AccessPolicy, page_id: UUID) -> PageText:
        organization_id = _organization(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            await require_archived_page(uow, policy, page_id, withdrawn_is_missing=True)
            content = await read_sealed_content(uow, organization_id, page_id)
            if content is None:
                raise NotFoundError()
            texts = {
                t.block_id: t
                for t in await page_text.current_of_page(uow.session, organization_id, page_id)
            }
            derived = await block_derivative.latest_of_page(uow.session, organization_id, page_id)
            records = await file_records(uow, organization_id, [d.file_id for d in derived])
        by_block: dict[UUID, list[DerivedFile]] = {}
        for item in derived:
            record = records.get(item.file_id)
            if record is None:
                continue
            by_block.setdefault(item.block_id, []).append(
                DerivedFile(
                    item.file_id,
                    item.kind,
                    record.media_type,
                    record.size_bytes,
                    item.engine,
                    item.engine_version,
                )
            )
        blocks = tuple(
            BlockText(
                block.id,
                block.position,
                block.type,
                _text(texts.get(block.id)),
                tuple(by_block.get(block.id, ())),
            )
            for block in sorted(content.blocks, key=lambda b: b.position)
        )
        return PageText(page_id, blocks)

    async def download_link(
        self, policy: AccessPolicy, page_id: UUID, file_id: UUID, downloads: FileDownloads
    ) -> DownloadLink:
        """A 60 s link for the positions file or a derivative of THIS page, else `404`."""
        organization_id = _organization(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            await require_archived_page(uow, policy, page_id, withdrawn_is_missing=True)
            allowed = {
                t.layout_file_id
                for t in await page_text.current_of_page(uow.session, organization_id, page_id)
                if t.layout_file_id is not None
            } | {
                d.file_id
                for d in await block_derivative.latest_of_page(
                    uow.session, organization_id, page_id
                )
            }
            if file_id not in allowed:
                raise NotFoundError()
            return await downloads.issue(
                uow,
                AuditActor.of(policy.context),
                organization_id,
                file_id,
                filename=str(file_id),
            )


def _organization(policy: AccessPolicy) -> UUID:
    organization_id = policy.context.organization_id
    if organization_id is None:
        raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
    return organization_id


def _text(row: page_text.CurrentText | None) -> RecognisedText | None:
    if row is None:
        return None
    return RecognisedText(
        row.engine, row.engine_version, row.quality_score, row.plain_text, row.layout_file_id
    )
