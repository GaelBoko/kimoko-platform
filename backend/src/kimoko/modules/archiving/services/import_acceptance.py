"""Archiving of the pages of an accepted import (E7.3c; API-15, R12, INV-1, INV-2, INV-6; ADR 0051).

`ImportService.accept` moved the import to `accepting` and wrote `ImportAccepted`; this runs in the
handler of that event. For each page, in order, two steps in two transactions:

1. the page is created as a draft at the end of the document (`add_imported_draft`) and its
   identifier is written in the preview (`created_page_id`, once): a run that stopped here finds
   it again, so a page is never created twice;
2. the draft is archived by `PageArchiveService.archive_reviewed`, which takes its own
   transactions: the number is given at the seal (INV-2) and the journal entry is written with it
   (INV-6). A page already sealed by an earlier run (`PAGE_SEALED`) is skipped.

The first refusal stops the run: the import becomes `failed` with the `error_code`, the pages
already archived stay archived (INV-1) and the draft of the page that failed stays in the document.
A failure that is not a refusal (store or database unavailable) is not caught: the job is retried
and resumes where it stopped. When every page is archived the import is `accepted` and
`IMPORT_ACCEPTED` is journalled.

The work is done with the rights of the author who accepted, read again from the database: an
author whose membership ended in between fails the import (`FORBIDDEN_ACTION`) rather than being
obeyed.
"""

from __future__ import annotations

from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, i18n
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.access import AccessPolicy, PolicyRegistry
from kimoko.modules.archiving.domain.imports import ImportState
from kimoko.modules.archiving.repositories import imports
from kimoko.modules.archiving.repositories.imports import ImportPreviewRecord, ImportRecord
from kimoko.modules.archiving.services.preview import PageArchiveService
from kimoko.modules.documents.api import PageDate, add_imported_draft, document_brief
from kimoko.modules.identity.api import display_names, member_policy

__all__ = ["ImportAcceptance"]

SYSTEM_ACTOR: Final = "system:import-acceptance"
_ANYONE: Final = UUID(int=0)  # `archivist=True` reads the import whoever created it
_LOCALE: Final = "fr"  # H-16: the default language of the interface


class ImportAcceptance:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        pages: PageArchiveService,
        registry: PolicyRegistry,
        audit: AuditLog | None = None,
    ) -> None:
        self._sessions = sessions
        self._pages = pages
        self._registry = registry
        self._audit = audit or AuditLog()

    async def run(self, organization_id: UUID, import_id: UUID) -> None:
        """Archive what is left of the import; nothing happens if it is no longer `accepting`."""
        async with UnitOfWork(self._sessions, DbScope.for_organization(organization_id)) as uow:
            if await imports.lock_state(uow.session, organization_id, import_id) is not (
                ImportState.ACCEPTING
            ):
                return  # accepted or failed by an earlier run of this very job
            record = await imports.read(
                uow.session, organization_id, import_id, user_id=_ANYONE, archivist=True
            )
            if record is None:  # the lock above found it
                return
            previews = await imports.list_previews(uow.session, organization_id, import_id)
            policy = await member_policy(uow, organization_id, record.created_by, self._registry)
        if policy is None:
            await self._fail(
                organization_id, import_id, None, AuditActor.system_actor(SYSTEM_ACTOR),
                ErrorCode.FORBIDDEN_ACTION,
            )  # fmt: skip
            return
        actor = AuditActor.of(policy.context)
        try:
            for preview in previews:
                await self._page(policy, organization_id, record, preview)
        except KimokoError as error:
            await self._fail(organization_id, import_id, policy, actor, error.code)
            return
        await self._done(organization_id, import_id, policy, actor, len(previews))

    async def _page(
        self,
        policy: AccessPolicy,
        organization_id: UUID,
        record: ImportRecord,
        preview: ImportPreviewRecord,
    ) -> None:
        page_id = await self._draft(policy, organization_id, record, preview)
        try:
            await self._pages.archive_reviewed(policy, page_id, locale=_LOCALE)
        except KimokoError as error:
            if error.code is not ErrorCode.PAGE_SEALED:  # sealed by an earlier run: go on
                raise

    async def _draft(
        self,
        policy: AccessPolicy,
        organization_id: UUID,
        record: ImportRecord,
        preview: ImportPreviewRecord,
    ) -> UUID:
        """The page of this preview: the one an earlier run created, else a new draft."""
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            state = await imports.lock_state(uow.session, organization_id, record.id)
            if state is not ImportState.ACCEPTING:
                raise KimokoError(ErrorCode.IMPORT_NOT_REVIEWABLE)
            fresh = await imports.lock_preview(
                uow.session, organization_id, record.id, preview.page_index
            )
            if fresh is None:  # the rows of an import are never deleted
                raise KimokoError(ErrorCode.INTERNAL_ERROR)
            if fresh.created_page_id is not None:
                return fresh.created_page_id
            brief = await document_brief(uow, organization_id, record.document_id)
            if brief is None:
                raise KimokoError(ErrorCode.INTERNAL_ERROR)
            author = (await display_names(uow, organization_id, [brief.author_id])).get(
                brief.author_id, ""
            )
            # DOM-10: «title — page n», undated, the author of the document, until the author edits
            title = fresh.title or i18n.translate(
                "archiving.import.default_page_title",
                _LOCALE,
                title=brief.title,
                number=fresh.page_index,
            )
            page_id = await add_imported_draft(
                uow,
                policy,
                record.document_id,
                title=title,
                page_date=PageDate(fresh.date_start, fresh.date_end, fresh.date_precision),
                author_label=author,
                unsourced_accepted=record.unsourced_accepted,
                sensitivity=fresh.sensitivity,
                file_id=fresh.rendition_file_id,
            )
            await imports.set_created_page(
                uow.session, organization_id, record.id, fresh.page_index, page_id
            )
            return page_id

    async def _fail(
        self,
        organization_id: UUID,
        import_id: UUID,
        policy: AccessPolicy | None,
        actor: AuditActor,
        code: ErrorCode,
    ) -> None:
        scope = DbScope.for_organization(organization_id)
        async with UnitOfWork(
            self._sessions, scope if policy is None else policy.context.db_scope()
        ) as uow:
            if await imports.lock_state(uow.session, organization_id, import_id) is not (
                ImportState.ACCEPTING
            ):
                return
            archived = await imports.archived_count(uow.session, organization_id, import_id)
            await imports.mark_failed(uow.session, organization_id, import_id, code=code.value)
            await self._audit.append(
                uow,
                actor,
                AuditOperation.IMPORT_ACCEPT_FAILED,
                "imported_file",
                import_id,
                {"error_code": code.value, "created_pages": archived},
            )

    async def _done(
        self,
        organization_id: UUID,
        import_id: UUID,
        policy: AccessPolicy,
        actor: AuditActor,
        page_count: int,
    ) -> None:
        user_id = policy.context.user_id
        assert user_id is not None  # a member
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            if await imports.lock_state(uow.session, organization_id, import_id) is not (
                ImportState.ACCEPTING
            ):
                return
            await imports.mark_accepted(
                uow.session, organization_id, import_id, user_id=user_id, at=clock.now()
            )
            await self._audit.append(
                uow,
                actor,
                AuditOperation.IMPORT_ACCEPTED,
                "imported_file",
                import_id,
                {"page_count": page_count},
            )
