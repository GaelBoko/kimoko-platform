"""Create, read and review an import (E7.3a, E7.3b, API-10; R13, INV-5, INV-10, INV-11, INV-12;
ADR 0047, ADR 0050).

`create` is one transaction: the file is checked (clean, an import original, brought in by the
caller), the document is created or locked (a sealed one takes no import), the import is inserted
and passes `uploaded → scanning → converting` (the antivirus concluded `clean` before the request,
so `scanning` is only a step), the journal entry is written and `ImportUploaded` goes to the outbox.
A refusal leaves nothing behind, a new document included.

Reads carry the rule of who sees an import (its creator or an archivist) in the statement: another
member's import is as absent as an unknown one (`404`). No page is created or changed here: pages
are archived only when the import is accepted (INV-1).

The review (E7.3b) is the creator's alone: an archivist reads (`403` on a write), another member
does not see the import (`404`). It happens in `awaiting_review` only (`409 IMPORT_NOT_REVIEWABLE`).
Editing a page's metadata takes the import row then the preview row (`FOR UPDATE`), checks
`If-Match` against the digest of the editable fields and puts `reviewed` back to false (H-39).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import i18n, ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError, NotFoundError
from kimoko.core.etag import check_if_match
from kimoko.core.events import Outbox
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.archiving.domain.imports import (
    ImportState,
    consent_blocked,
    is_reviewable,
    page_etag,
    refuse_sacred,
    unreviewed,
)
from kimoko.modules.archiving.events import ImportAccepted, ImportUploaded
from kimoko.modules.archiving.repositories import imports
from kimoko.modules.archiving.repositories.imports import ImportPreviewRecord, ImportRecord
from kimoko.modules.documents.api import (
    SENSITIVITIES,
    ImportDocument,
    ImportTarget,
    PageDate,
    UploadedFiles,
    create_import_document,
    document_brief,
    lock_import_document,
    validate_date,
    validate_labels,
)
from kimoko.modules.storage.api import (
    DownloadLink,
    FileDownloads,
    FileRole,
    ScanState,
    hold_file,
)

__all__ = ["ImportPageView", "ImportService", "ImportView", "NewDocument"]

_UPLOAD_PURPOSE = "import"  # `UploadPurpose.IMPORT`: ingestion is a sibling layer, not importable
_SLUG_ATTEMPTS = 3


@dataclass(frozen=True, slots=True)
class NewDocument:
    title: str
    description: str | None = None


@dataclass(frozen=True, slots=True)
class ImportView:
    record: ImportRecord
    archived_pages: int


@dataclass(frozen=True, slots=True)
class ImportPageView:
    """A preview with the defaults of DOM-10 where the author has not decided yet."""

    index: int
    title: str
    title_is_default: bool
    date_start: date | None
    date_end: date | None
    date_precision: str
    sensitivity: str
    author_id: UUID
    reviewed: bool
    rendition_file_id: UUID
    preview_file_id: UUID
    created_page_id: UUID | None
    etag: str


class ImportService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], uploads: UploadedFiles) -> None:
        self._sessions = sessions
        self._uploads = uploads
        self._audit = AuditLog()

    async def create(
        self,
        policy: AccessPolicy,
        *,
        file_id: UUID,
        new_document: NewDocument | None,
        document_id: UUID | None,
        on_commit: CommitHook[ImportView] | None = None,
    ) -> ImportView:
        if (new_document is None) == (document_id is None):
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR,
                field_errors=[FieldError("document", "INVALID", "invalid")],
            )
        for attempt in range(_SLUG_ATTEMPTS):
            try:
                return await self._create(policy, file_id, new_document, document_id, on_commit)
            except (
                KimokoError
            ) as error:  # a concurrent creation took the slug between read and commit
                if error.code is not ErrorCode.SLUG_TAKEN or attempt == _SLUG_ATTEMPTS - 1:
                    raise
        raise AssertionError("unreachable")  # pragma: no cover

    async def _create(
        self,
        policy: AccessPolicy,
        file_id: UUID,
        new_document: NewDocument | None,
        document_id: UUID | None,
        on_commit: CommitHook[ImportView] | None,
    ) -> ImportView:
        organization_id, user_id = _member(policy)
        policy.require(Permission.DOCUMENT_IMPORT, ImportTarget(organization_id))
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            media_type = await self._check_file(uow, organization_id, user_id, file_id)
            target: ImportDocument
            if new_document is not None:
                target = await create_import_document(
                    uow,
                    policy,
                    title=new_document.title,
                    description=new_document.description,
                    audit=self._audit,
                )
            else:
                assert document_id is not None
                target = await lock_import_document(uow, policy, document_id)
                if await imports.has_active(uow.session, organization_id, target.id):
                    raise KimokoError(ErrorCode.IMPORT_IN_PROGRESS)  # R13
            import_id = ids.new_id()
            await imports.insert(
                uow.session,
                organization_id,
                import_id,
                document_id=target.id,
                original_file_id=file_id,
                original_format=media_type,
                user_id=user_id,
            )
            await imports.set_state(uow.session, organization_id, import_id, ImportState.SCANNING)
            await imports.set_state(uow.session, organization_id, import_id, ImportState.CONVERTING)
            actor = AuditActor.of(policy.context)
            await self._audit.append(
                uow,
                actor,
                AuditOperation.IMPORT_UPLOADED,
                "imported_file",
                import_id,
                {"document_id": str(target.id), "original_format": media_type},
            )
            await Outbox().add(
                uow,
                actor,
                ImportUploaded(
                    imported_file_id=import_id,
                    document_id=target.id,
                    original_file_id=file_id,
                    original_format=media_type,
                ),
            )
            view = await self._view(uow, policy, import_id)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def read(self, policy: AccessPolicy, import_id: UUID) -> ImportView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            return await self._view(uow, policy, import_id)

    async def pages(
        self, policy: AccessPolicy, import_id: UUID, *, locale: str
    ) -> list[ImportPageView]:
        organization_id, _ = _member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            view = await self._view(uow, policy, import_id)
            brief = await document_brief(uow, organization_id, view.record.document_id)
            if brief is None:  # the foreign key forbids it
                raise NotFoundError()
            previews = await imports.list_previews(uow.session, organization_id, import_id)
        return [_page(import_id, preview, brief, locale) for preview in previews]

    # --- Review (E7.3b) --------------------------------------------------------------------

    async def update_page(
        self,
        policy: AccessPolicy,
        import_id: UUID,
        index: int,
        *,
        if_match: str | None,
        changes: Mapping[str, Any],
        locale: str,
    ) -> ImportPageView:
        """`title` (`None`: the default of DOM-10), `date` (`None`: undated) and `sensitivity`,
        only those sent. A change puts the page back to not reviewed (H-39); no change, no write."""
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            organization_id, record, preview = await self._reviewable(uow, policy, import_id, index)
            check_if_match(if_match, _etag(import_id, preview))
            title, page_date, sensitivity = _validated(preview, changes)
            fields = sorted(_changed(preview, title, page_date, sensitivity))
            if fields:
                await imports.update_preview(
                    uow.session,
                    organization_id,
                    import_id,
                    index,
                    title=title,
                    date_start=page_date.start,
                    date_end=page_date.end,
                    date_precision=page_date.precision,
                    sensitivity=sensitivity,
                    reviewed=False,
                )
                await self._audit.append(
                    uow,
                    AuditActor.of(policy.context),
                    AuditOperation.IMPORT_PAGE_EDITED,
                    "imported_file",
                    import_id,
                    {"page_index": index, "fields": fields},  # names only, never the content
                )
            return await self._page_view(uow, record, organization_id, index, locale)

    async def review_page(
        self, policy: AccessPolicy, import_id: UUID, index: int, *, locale: str
    ) -> ImportPageView:
        """Marks the page as checked. Replayed, it changes and journals nothing."""
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            organization_id, record, preview = await self._reviewable(uow, policy, import_id, index)
            if not preview.reviewed:
                await imports.update_preview(
                    uow.session,
                    organization_id,
                    import_id,
                    index,
                    title=preview.title,
                    date_start=preview.date_start,
                    date_end=preview.date_end,
                    date_precision=preview.date_precision,
                    sensitivity=preview.sensitivity,
                    reviewed=True,
                )
                await self._audit.append(
                    uow,
                    AuditActor.of(policy.context),
                    AuditOperation.IMPORT_PAGE_REVIEWED,
                    "imported_file",
                    import_id,
                    {"page_index": index},
                )
            return await self._page_view(uow, record, organization_id, index, locale)

    async def reject(
        self,
        policy: AccessPolicy,
        import_id: UUID,
        *,
        on_commit: CommitHook[ImportView] | None = None,
    ) -> ImportView:
        """`awaiting_review → rejected`. No page was created (INV-1); the document stays in
        construction and may receive another import (R13). The original is purged from `working`
        after 30 days (ADR 0038)."""
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            organization_id, _ = await self._own_import(uow, policy, import_id)
            await self._require_reviewable(uow, organization_id, import_id)
            await imports.set_state(uow.session, organization_id, import_id, ImportState.REJECTED)
            await self._audit.append(
                uow,
                AuditActor.of(policy.context),
                AuditOperation.IMPORT_REJECTED,
                "imported_file",
                import_id,
                {},
            )
            view = await self._view(uow, policy, import_id)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def accept(
        self,
        policy: AccessPolicy,
        import_id: UUID,
        *,
        unsourced_accepted: bool,
        on_commit: CommitHook[ImportView] | None = None,
    ) -> ImportView:
        """`awaiting_review → accepting` and `ImportAccepted` (API-15, R12). Every page must be
        reviewed (`422 IMPORT_PAGES_NOT_REVIEWED`, `pages`) and none may need a consent that no
        page can hold yet (`422 CONSENT_REQUIRED`, `pages`, DOM-10). The pages are archived by
        `archiving.on_import_accepted`; the author's one answer about « Non sourcé » covers the
        whole import (DOM-10). `IMPORT_ACCEPTED` is journalled after the last page."""
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            organization_id, record = await self._own_import(uow, policy, import_id)
            await self._require_reviewable(uow, organization_id, import_id)
            previews = await imports.list_previews(uow.session, organization_id, import_id)
            missing = unreviewed((p.page_index, p.reviewed) for p in previews)
            if missing or not previews:
                raise KimokoError(
                    ErrorCode.IMPORT_PAGES_NOT_REVIEWED, extensions={"pages": missing}
                )
            blocked = consent_blocked((p.page_index, p.sensitivity) for p in previews)
            if blocked:
                raise KimokoError(ErrorCode.CONSENT_REQUIRED, extensions={"pages": blocked})
            await imports.mark_accepting(
                uow.session, organization_id, import_id, unsourced_accepted=unsourced_accepted
            )
            await Outbox().add(
                uow,
                AuditActor.of(policy.context),
                ImportAccepted(
                    imported_file_id=import_id,
                    document_id=record.document_id,
                    page_count=len(previews),
                ),
            )
            view = await self._view(uow, policy, import_id)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def download_link(
        self, policy: AccessPolicy, import_id: UUID, file_id: UUID, downloads: FileDownloads
    ) -> DownloadLink:
        """A 60 s link for a converted file of THIS import, else `404`."""
        organization_id, _ = _member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            await self._view(uow, policy, import_id)
            if file_id not in await imports.file_ids(uow.session, organization_id, import_id):
                raise NotFoundError()
            return await downloads.issue(
                uow, AuditActor.of(policy.context), organization_id, file_id, filename=str(file_id)
            )

    # --- Internals -------------------------------------------------------------------------

    async def _own_import(
        self, uow: UnitOfWork, policy: AccessPolicy, import_id: UUID
    ) -> tuple[UUID, ImportRecord]:
        """The import for a write: the right first (`403`), then the creator alone. An archivist
        who reads it is refused (`403`); whoever may not read it does not see it (`404`)."""
        organization_id, user_id = _member(policy)
        policy.require(Permission.DOCUMENT_IMPORT, ImportTarget(organization_id))
        record = await imports.read(
            uow.session,
            organization_id,
            import_id,
            user_id=user_id,
            archivist=policy.holds_role(("archivist",)),
        )
        if record is None:
            raise NotFoundError()
        if record.created_by != user_id:
            raise KimokoError(ErrorCode.FORBIDDEN_ACTION)
        return organization_id, record

    async def _require_reviewable(
        self, uow: UnitOfWork, organization_id: UUID, import_id: UUID
    ) -> None:
        """Locks the import row (API-03); the state decides, after the lock."""
        state = await imports.lock_state(uow.session, organization_id, import_id)
        if state is None:
            raise NotFoundError()
        if not is_reviewable(state):
            raise KimokoError(ErrorCode.IMPORT_NOT_REVIEWABLE)

    async def _reviewable(
        self, uow: UnitOfWork, policy: AccessPolicy, import_id: UUID, index: int
    ) -> tuple[UUID, ImportRecord, ImportPreviewRecord]:
        organization_id, record = await self._own_import(uow, policy, import_id)
        await self._require_reviewable(uow, organization_id, import_id)
        preview = await imports.lock_preview(uow.session, organization_id, import_id, index)
        if preview is None:
            raise NotFoundError()
        return organization_id, record, preview

    async def _page_view(
        self, uow: UnitOfWork, record: ImportRecord, organization_id: UUID, index: int, locale: str
    ) -> ImportPageView:
        """The page as it stands now, after a possible write."""
        preview = await imports.lock_preview(uow.session, organization_id, record.id, index)
        brief = await document_brief(uow, organization_id, record.document_id)
        if preview is None or brief is None:  # the locks above forbid it
            raise NotFoundError()
        return _page(record.id, preview, brief, locale)

    async def _view(self, uow: UnitOfWork, policy: AccessPolicy, import_id: UUID) -> ImportView:
        organization_id, user_id = _member(policy)
        record = await imports.read(
            uow.session,
            organization_id,
            import_id,
            user_id=user_id,
            archivist=policy.holds_role(("archivist",)),
        )
        if record is None:
            raise NotFoundError()
        archived = await imports.archived_count(uow.session, organization_id, import_id)
        return ImportView(record, archived)

    async def _check_file(
        self, uow: UnitOfWork, organization_id: UUID, user_id: UUID, file_id: UUID
    ) -> str:
        """A clean import original the caller brought in: unknown and someone else's look alike."""
        record = await hold_file(uow, organization_id, file_id)
        if (
            record is None
            or record.role is not FileRole.IMPORT_ORIGINAL
            or not await self._uploads.uploaded_by(
                uow, organization_id, user_id, file_id, purpose=_UPLOAD_PURPOSE
            )
        ):
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR,
                field_errors=[FieldError("file_id", "UNKNOWN_FILE", "invalid")],
            )
        if record.scan_state is not ScanState.CLEAN:
            raise KimokoError(ErrorCode.FILE_NOT_CLEAN)  # INV-11
        return record.media_type


def _member(policy: AccessPolicy) -> tuple[UUID, UUID]:
    context = policy.context
    if context.organization_id is None or context.user_id is None:
        raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
    return context.organization_id, context.user_id


def _etag(import_id: UUID, preview: ImportPreviewRecord) -> str:
    return page_etag(
        import_id,
        preview.page_index,
        title=preview.title,
        date_start=preview.date_start,
        date_end=preview.date_end,
        date_precision=preview.date_precision,
        sensitivity=preview.sensitivity,
        reviewed=preview.reviewed,
    )


def _validated(
    preview: ImportPreviewRecord, changes: Mapping[str, Any]
) -> tuple[str | None, PageDate, str]:
    """The metadata after the change, each field validated as in a page in construction."""
    title: str | None = preview.title
    if "title" in changes:
        title = changes["title"]
        validate_labels(title=title)
    page_date = PageDate(preview.date_start, preview.date_end, preview.date_precision)
    if "date" in changes:
        sent: PageDate | None = changes["date"]
        page_date = (
            validate_date(None, None, "undated")
            if sent is None
            else validate_date(sent.start, sent.end, sent.precision)
        )
    sensitivity = preview.sensitivity
    if "sensitivity" in changes:
        sensitivity = changes["sensitivity"]
        if sensitivity not in SENSITIVITIES:
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR,
                field_errors=[FieldError("sensitivity", "INVALID", "invalid")],
            )
        refuse_sacred(sensitivity)  # INV-12
    return title, page_date, sensitivity


def _changed(
    preview: ImportPreviewRecord, title: str | None, page_date: PageDate, sensitivity: str
) -> list[str]:
    changed: list[str] = []
    if title != preview.title:
        changed.append("title")
    if page_date != PageDate(preview.date_start, preview.date_end, preview.date_precision):
        changed.append("date")
    if sensitivity != preview.sensitivity:
        changed.append("sensitivity")
    return changed


def _page(
    import_id: UUID, preview: ImportPreviewRecord, document: ImportDocument, locale: str
) -> ImportPageView:
    """DOM-10: «title — page n», undated, the author of the document, until the author edits."""
    is_default = preview.title is None
    title = (
        i18n.translate(
            "archiving.import.default_page_title",
            locale,
            title=document.title,
            number=preview.page_index,
        )
        if preview.title is None
        else preview.title
    )
    return ImportPageView(
        index=preview.page_index,
        title=title,
        title_is_default=is_default,
        date_start=preview.date_start,
        date_end=preview.date_end,
        date_precision=preview.date_precision,
        sensitivity=preview.sensitivity,
        author_id=document.author_id,
        reviewed=preview.reviewed,
        rendition_file_id=preview.rendition_file_id,
        preview_file_id=preview.preview_file_id,
        created_page_id=preview.created_page_id,
        etag=_etag(import_id, preview),
    )
