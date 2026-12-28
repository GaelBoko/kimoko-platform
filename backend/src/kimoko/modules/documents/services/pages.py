"""Pages in construction (API_SPECIFICATION.md §8.3; P2, H-07, R1, R7).

The order of the checks and the locks are those of `common.py`. Each write is journalled in the
same transaction with identifiers and field names only (INV-6). Blocks given with a new page are
added in the same transaction (E4.4); those of a withdrawn page are not given (H-02).

An erratum (E8.2; R3, DOM-03, DOM-09) is a draft added at the end of the document of the archived
page it corrects. A page shows the page it corrects and its **archived** errata only: an erratum in
construction never shows on the page it corrects (INV-4, INV-9).
"""

from __future__ import annotations

import builtins
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import i18n, ids
from kimoko.core.audit import AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.core.etag import etag_of
from kimoko.core.idempotency import CommitHook
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.domain.blocks import MAX_BLOCKS, NewBlock
from kimoko.modules.documents.domain.pages import (
    UNDATED,
    PageDate,
    moved_positions,
    validate_date,
    validate_labels,
)
from kimoko.modules.documents.policies import DocumentTarget
from kimoko.modules.documents.repositories import pages
from kimoko.modules.documents.repositories.pages import PageRecord
from kimoko.modules.documents.services.blocks import BlockView, insert_block, read_blocks
from kimoko.modules.documents.services.common import (
    PageSeal,
    PageSeals,
    PageWithdrawal,
    PageWithdrawals,
    UploadedFiles,
    draft_for_write,
    journal,
    journal_quarantine_read,
    load_target,
    member,
    read_document,
    read_page,
)
from kimoko.modules.documents.services.consents import (
    ConsentView,
    delete_with_draft,
    page_consents,
)

__all__ = ["PageListing", "PageReference", "PageService", "PageView"]

_ENDPOINT = "GET /documents/{id}/pages"
_STATES = (None, "draft", "archived", "withdrawn")
_ERRATUM_TITLE = "documents.erratum.default_title"


@dataclass(frozen=True, slots=True)
class PageReference:
    """A page named by its identifier and its number (an erratum and the page it corrects)."""

    page_id: UUID
    number: int


@dataclass(frozen=True, slots=True)
class PageView:
    record: PageRecord
    etag: str
    can: dict[str, bool]
    blocks: builtins.list[BlockView] = field(default_factory=list)
    consents: list[ConsentView] = field(default_factory=list)  # of the page itself
    seal: PageSeal | None = None  # read by `get` only: the other views are drafts
    withdrawal: PageWithdrawal | None = None  # read by `get` only, for a withdrawn page (H-02)
    document_title: str = ""
    corrects_page: PageReference | None = None  # the page this erratum corrects
    errata: list[PageReference] = field(default_factory=list)  # archived errata only


@dataclass(frozen=True, slots=True)
class PageListing:
    items: list[PageRecord]
    next_cursor: str | None


class PageService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        cursors: CursorCodec,
        uploads: UploadedFiles | None = None,
        seals: PageSeals | None = None,
        withdrawals: PageWithdrawals | None = None,
    ) -> None:
        self._sessions = sessions
        self._cursors = cursors
        self._uploads = uploads  # needed to create a page with blocks
        self._seals = seals  # needed to read a page
        self._withdrawals = withdrawals  # needed to read a withdrawn page (E12.4b3)

    async def list(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        state: str | None,
        limit: int,
        cursor: str | None,
    ) -> PageListing:
        organization_id, user_id = member(policy)
        if state not in _STATES:
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR,
                field_errors=[FieldError("state", "INVALID", "invalid")],
            )
        scope = query_scope(
            _ENDPOINT, org=str(organization_id), user=str(user_id), document=str(document_id),
            state=state,
        )  # fmt: skip
        after = None if cursor is None else _after(self._cursors.decode(cursor, scope=scope))
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            await read_document(uow, policy, document_id)
            rows = await pages.read_many(
                uow.session,
                policy,
                organization_id,
                document_id,
                state=state,
                after=after,
                limit=limit + 1,
            )
        items, next_cursor = rows[:limit], None
        if len(rows) > limit:
            last = items[-1]
            position = (
                ("1", str(last.draft_position))
                if last.state == "draft"
                else ("0", str(last.number))
            )
            next_cursor = self._cursors.encode(CursorPosition(scope, position))
        return PageListing(items, next_cursor)

    async def get(self, policy: AccessPolicy, page_id: UUID) -> PageView:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record = await read_page(uow, policy, page_id)
            document = await read_document(uow, policy, record.document_id)
            withdrawal = None
            if record.state == "withdrawn":
                if self._withdrawals is None:
                    raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
                withdrawal = await self._withdrawals.read(
                    uow, policy, document.organization_id, page_id
                )
            # H-02: the content of a withdrawn page is read by its two approvers only, and
            # each of their reads is journalled (E12.4b3).
            opened = withdrawal is not None and withdrawal.quarantine_read
            view = await _view(
                uow, policy, record, await load_target(uow, document), quarantine_open=opened
            )
            if record.state == "draft":
                return view
            if self._seals is None:
                raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
            if opened and withdrawal is not None:
                await journal_quarantine_read(uow, policy, record, withdrawal)
            seal = await self._seals.read(uow, document.organization_id, page_id)
            return replace(view, seal=seal, document_title=document.title, withdrawal=withdrawal)

    async def create(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        title: str = "",
        section_label: str | None = None,
        page_date: PageDate | None = None,
        author_label: str | None = None,
        unsourced_accepted: bool = False,
        blocks: Sequence[NewBlock] = (),
        on_commit: CommitHook[PageView] | None = None,
    ) -> PageView:
        organization_id, user_id = member(policy)
        validate_labels(title=title, section_label=section_label, author_label=author_label)
        page_date = (
            UNDATED
            if page_date is None
            else validate_date(page_date.start, page_date.end, page_date.precision)
        )
        if len(blocks) > MAX_BLOCKS:
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR,
                field_errors=[FieldError("blocks", "TOO_MANY", "invalid")],
            )
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            document = await read_document(uow, policy, document_id, lock=True)
            target = await load_target(uow, document)
            policy.require(Permission.PAGE_DRAFT_WRITE, target)
            if document.state == "sealed":
                raise KimokoError(ErrorCode.DOCUMENT_SEALED)  # INV-10
            page_id = ids.new_id()
            await pages.insert(
                uow.session,
                page_id=page_id,
                organization_id=organization_id,
                document_id=document_id,
                created_by=user_id,
                title=title,
                section_label=section_label,
                page_date=page_date,
                author_label=author_label,
                unsourced_accepted=unsourced_accepted,
            )
            for block in blocks:
                if self._uploads is None:
                    raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
                await insert_block(
                    uow, policy, self._uploads, page_id, block, default_language=document.language
                )
            await journal(
                uow, policy, AuditOperation.PAGE_CREATED, "page", page_id,
                {"document_id": str(document_id), "blocks": len(blocks)},
            )  # fmt: skip
            view = await _view(uow, policy, await read_page(uow, policy, page_id), target)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def create_erratum(
        self,
        policy: AccessPolicy,
        corrected_page_id: UUID,
        *,
        title: str | None = None,
        locale: str = i18n.DEFAULT_LOCALE,
        on_commit: CommitHook[PageView] | None = None,
    ) -> PageView:
        """A draft at the end of the document that corrects an archived page (P7, R3).

        Checks, in order: the page is readable (else 404), `page.draft.write` on its document,
        the document is not sealed (`DOCUMENT_SEALED`, DOM-09, INV-10), the page is archived
        (`ERRATUM_TARGET_INVALID`, DOM-03). A missing or blank title takes « Erratum — page n »
        in the language of the request. `PAGE_ERRATUM_ADDED` is journalled at its archiving."""
        organization_id, user_id = member(policy)
        validate_labels(title=title)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            found = await read_page(uow, policy, corrected_page_id)
            document = await read_document(uow, policy, found.document_id, lock=True)
            target = await load_target(uow, document)
            policy.require(Permission.PAGE_DRAFT_WRITE, target)
            if document.state == "sealed":
                raise KimokoError(ErrorCode.DOCUMENT_SEALED)  # DOM-09, INV-10
            corrected = await read_page(uow, policy, corrected_page_id)  # under the lock
            if corrected.state != "archived" or corrected.number is None:
                raise KimokoError(ErrorCode.ERRATUM_TARGET_INVALID)  # DOM-03
            if title is None or not title.strip():
                title = i18n.translate(_ERRATUM_TITLE, locale, number=corrected.number)
            page_id = ids.new_id()
            await pages.insert(
                uow.session,
                page_id=page_id,
                organization_id=organization_id,
                document_id=document.id,
                created_by=user_id,
                title=title,
                section_label=None,
                page_date=UNDATED,
                author_label=None,
                unsourced_accepted=False,
                corrects_page_id=corrected.id,
            )
            await journal(
                uow, policy, AuditOperation.PAGE_CREATED, "page", page_id,
                {"document_id": str(document.id), "blocks": 0,
                 "corrects_page_id": str(corrected.id)},
            )  # fmt: skip
            view = await _view(uow, policy, await read_page(uow, policy, page_id), target)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def update(
        self,
        policy: AccessPolicy,
        page_id: UUID,
        *,
        if_match: str | None,
        changes: dict[str, Any],
    ) -> PageView:
        """`changes`: the fields sent, among `title`, `section_label`, `author_label`,
        `unsourced_accepted` and `date` (a `PageDate`, or `None` for undated)."""
        organization_id, _ = member(policy)
        columns = _columns(changes)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, _document, target = await draft_for_write(uow, policy, page_id, if_match)
            columns = {k: v for k, v in columns.items() if getattr(record, k) != v}
            if columns:
                await pages.update(uow.session, organization_id, page_id, columns)
                await journal(
                    uow, policy, AuditOperation.PAGE_DRAFT_UPDATED, "page", page_id,
                    {"document_id": str(record.document_id), "fields": sorted(columns)},
                )  # fmt: skip
                record = await read_page(uow, policy, page_id)
            return await _view(uow, policy, record, target)

    async def delete(self, policy: AccessPolicy, page_id: UUID, *, if_match: str | None) -> None:
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record, _document, _target = await draft_for_write(uow, policy, page_id, if_match)
            await delete_with_draft(uow, policy, page_id)  # ADR 0026
            await pages.delete(uow.session, organization_id, page_id)
            await journal(
                uow, policy, AuditOperation.PAGE_DELETED_DRAFT, "page", page_id,
                {"document_id": str(record.document_id)},
            )  # fmt: skip

    async def reorder(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        draft_page_ids: Sequence[UUID],
        *,
        on_commit: CommitHook[builtins.list[PageRecord]] | None = None,
    ) -> builtins.list[PageRecord]:
        """`draft_page_ids`: every draft the caller sees, in the new order (H-07)."""
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            document = await read_document(uow, policy, document_id, lock=True)
            policy.require(Permission.PAGE_DRAFT_WRITE, await load_target(uow, document))
            current = await pages.draft_positions(uow.session, policy, organization_id, document_id)
            moved = moved_positions(current, draft_page_ids)
            if moved:
                await pages.set_positions(uow.session, organization_id, moved)
                await journal(
                    uow, policy, AuditOperation.PAGE_REORDERED, "document", document_id,
                    {"moved": len(moved)},
                )  # fmt: skip
            drafts = await pages.read_many(
                uow.session, policy, organization_id, document_id, state="draft"
            )
            if on_commit is not None:
                await on_commit(uow, drafts)
        return drafts


def _columns(changes: dict[str, Any]) -> dict[str, Any]:
    columns = dict(changes)
    for name in ("title", "unsourced_accepted"):
        if name in columns and columns[name] is None:
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR, field_errors=[FieldError(name, "INVALID", "invalid")]
            )
    validate_labels(
        title=columns.get("title"),
        section_label=columns.get("section_label"),
        author_label=columns.get("author_label"),
    )
    if "date" in columns:
        value: PageDate = columns.pop("date") or UNDATED
        value = validate_date(value.start, value.end, value.precision)
        columns.update(
            page_date_start=value.start, page_date_end=value.end, date_precision=value.precision
        )
    return columns


async def _view(
    uow: UnitOfWork,
    policy: AccessPolicy,
    record: PageRecord,
    target: DocumentTarget,
    *,
    quarantine_open: bool = False,
) -> PageView:
    draft = record.state == "draft"
    can = {
        "edit": draft and policy.can(Permission.PAGE_DRAFT_WRITE, target),
        # H-08: a guest writes drafts but never archives. INV-10: nor anyone once sealed.
        "archive": draft
        and target.state != "sealed"
        and policy.can(Permission.PAGE_ARCHIVE, target),
        # DOM-03: an archived page only; DOM-09: never once sealed. A guest may prepare one.
        "create_erratum": record.state == "archived"
        and target.state != "sealed"
        and policy.can(Permission.PAGE_DRAFT_WRITE, target),
    }
    # Blocks of a withdrawn page stay in quarantine: shown to its two approvers only (H-02).
    hidden = record.state == "withdrawn" and not quarantine_open
    content = [] if hidden else await read_blocks(uow, policy, record.id)
    agreed = [] if hidden else await page_consents(uow, policy, record.id)
    own = [c for c in agreed if c.record.block_id is None]
    corrects = await _corrected(uow, policy, record)
    # A draft is never corrected; the view keeps archived errata only (INV-4, INV-9).
    errata = (
        []
        if record.state == "draft"
        else [PageReference(i, n) for i, n in await pages.errata_of(uow.session, record.id)]
    )
    return PageView(
        record,
        etag_of(record.id, record.updated_at),
        can,
        content,
        own,
        corrects_page=corrects,
        errata=errata,
    )


async def _corrected(
    uow: UnitOfWork, policy: AccessPolicy, record: PageRecord
) -> PageReference | None:
    """The page an erratum corrects: archived or withdrawn, in the same document (DOM-03), so
    readable by whoever reads the erratum."""
    if record.corrects_page_id is None:
        return None
    organization_id, _ = member(policy)
    number = await pages.number_of(uow.session, organization_id, record.corrects_page_id)
    return None if number is None else PageReference(record.corrects_page_id, number)


def _after(position: CursorPosition) -> tuple[int, int]:
    try:
        group, key = position.after
        return int(str(group)), int(str(key))
    except ValueError:
        raise KimokoError(ErrorCode.INVALID_CURSOR) from None
