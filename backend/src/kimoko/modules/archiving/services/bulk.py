"""Grouped archiving of the drafts of a document (API_SPECIFICATION.md §9.3; H-07, ADR 0036).

One transaction per page, in the order given, through `PageArchiveService.archive`: every check,
lock and journal entry of the single archiving applies. The first failure stops the run; the pages
already archived stay archived (INV-1).

The idempotent response can only be stored once the run is over. A run that was interrupted is
therefore sent again with nothing stored: a page already sealed by the same person from the very
preview its token names is reported `archived`, and the run goes on.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.archiving.domain.bulk import in_display_order
from kimoko.modules.archiving.repositories import seal
from kimoko.modules.archiving.services.preview import PageArchiveService
from kimoko.modules.documents.api import (
    bulk_archive_allowed,
    read_archived_page,
    read_bulk_selection,
)
from kimoko.modules.identity.api import organization_settings
from kimoko.modules.storage.api import file_records

__all__ = ["BulkArchiveService", "BulkItem", "BulkResult"]


@dataclass(frozen=True, slots=True)
class BulkItem:
    page_id: UUID
    archive_token: str


@dataclass(frozen=True, slots=True)
class BulkResult:
    page_id: UUID
    outcome: Literal["archived", "failed", "not_attempted"]
    number: int | None = None
    sealed_hash: str | None = None
    error: ErrorCode | None = None


class BulkArchiveService:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], pages: PageArchiveService
    ) -> None:
        self._sessions = sessions
        self._pages = pages

    async def archive(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        items: Sequence[BulkItem],
        *,
        confirm: bool,
        on_commit: CommitHook[tuple[BulkResult, ...]] | None = None,
    ) -> tuple[BulkResult, ...]:
        """Everything about the selection is checked before the first page is archived."""
        if not confirm:
            raise KimokoError(ErrorCode.ARCHIVE_CONFIRMATION_REQUIRED)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            selected = await read_bulk_selection(  # 404, 403, DOCUMENT_SEALED
                uow, policy, document_id, [item.page_id for item in items]
            )
            organization_id = policy.context.organization_id
            assert organization_id is not None  # `read_bulk_selection` required it
            settings = await organization_settings(uow, organization_id)
        if not bulk_archive_allowed(settings):
            raise KimokoError(ErrorCode.FORBIDDEN_ACTION)
        order = [
            (p.state == "draft", (p.draft_position if p.state == "draft" else p.number) or 0)
            for p in selected
        ]
        if not in_display_order(order):
            raise KimokoError(ErrorCode.BULK_ORDER_INVALID)

        results: list[BulkResult] = []
        for item in items:
            if results and results[-1].outcome != "archived":
                results.append(BulkResult(item.page_id, "not_attempted"))
                continue
            results.append(await self._one(policy, item))
        done = tuple(results)
        if on_commit is not None:
            async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
                await on_commit(uow, done)
        return done

    async def _one(self, policy: AccessPolicy, item: BulkItem) -> BulkResult:
        try:
            done = await self._pages.archive(
                policy, item.page_id, archive_token=item.archive_token, confirm=True
            )
        except KimokoError as error:
            if error.code is ErrorCode.PAGE_SEALED:
                earlier = await self._sealed_from_this_preview(policy, item)
                if earlier is not None:
                    return earlier
            return BulkResult(item.page_id, "failed", error=error.code)
        sealed = done.sealed
        return BulkResult(item.page_id, "archived", sealed.number, sealed.sealed_hash)

    async def _sealed_from_this_preview(
        self, policy: AccessPolicy, item: BulkItem
    ) -> BulkResult | None:
        """The page as an earlier run of this very request left it, else `None`: same person,
        and the sealed PDF is the one the (still valid) token was issued for."""
        organization_id = policy.context.organization_id
        user_id = policy.context.user_id
        assert organization_id is not None  # a member: the selection was read
        assert user_id is not None
        digest = self._pages.previewed_digest(
            item.archive_token, item.page_id, organization_id, user_id
        )
        if digest is None:
            return None
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            page = await read_archived_page(uow, policy, item.page_id)
            if page is None:
                return None
            signer = await seal.sealed_by(uow.session, organization_id, item.page_id)
            files = await file_records(uow, organization_id, [page.archival_file_id])
        file = files.get(page.archival_file_id)
        if signer != user_id or file is None or file.sha256 != digest:
            return None
        return BulkResult(item.page_id, "archived", page.number, page.sealed_hash)
