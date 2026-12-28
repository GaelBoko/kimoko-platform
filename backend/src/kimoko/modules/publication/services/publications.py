"""The publications as members read them (API_SPECIFICATION.md §9.6; E12.1c1, ADR 0085).

`document.read` decides (H-21): the list holds the publications of the documents the caller
reads, filtered in the statement (INV-4); a publication of another document or organisation is a
`404` (INV-5). The reason of a withdrawal or a suspension is shown only to who may authorise the
publication of the document (`publication.authorize`): a moderation reason is not for every
reader. The public link is given only while the publication is online.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.etag import etag_of
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.api import read_publishable_document, readable_document_ids
from kimoko.modules.identity.api import organization_brief
from kimoko.modules.publication.domain.publication_state import PublicationState, can_move
from kimoko.modules.publication.repositories import publication_reads as reads
from kimoko.modules.publication.repositories.publication_reads import (
    HistoryEntry,
    PublicationRow,
    PublishedPageRow,
)

__all__ = [
    "HistoryPage",
    "PublicationActions",
    "PublicationDetail",
    "PublicationListPage",
    "PublicationQueryService",
    "PublicationSummary",
]

_REASON: Final = "reason"  # the key of `details` that holds the reason a member gave


@dataclass(frozen=True, slots=True)
class PublicationSummary:
    row: PublicationRow
    public_url: str | None


@dataclass(frozen=True, slots=True)
class PublicationListPage:
    items: Sequence[PublicationSummary]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class PublicationActions:
    update: bool
    withdraw: bool
    suspend: bool
    resume: bool


@dataclass(frozen=True, slots=True)
class PublicationDetail:
    row: PublicationRow
    public_url: str | None
    pages: Sequence[PublishedPageRow]
    can: PublicationActions

    @property
    def etag(self) -> str:
        return etag_of(self.row.id, self.row.updated_at)


@dataclass(frozen=True, slots=True)
class HistoryPage:
    items: Sequence[HistoryEntry]
    next_cursor: str | None


def _public_url(portal_url: str | None, org_slug: str | None, row: PublicationRow) -> str | None:
    """The page of the portal (`/p/{org}/{slug}`, H-18), only while the publication is online."""
    if portal_url is None or org_slug is None or row.state is not PublicationState.PUBLISHED:
        return None
    return f"{portal_url.rstrip('/')}/p/{org_slug}/{row.public_slug}"


def _after(cursors: CursorCodec, cursor: str | None, scope: str) -> tuple[datetime, UUID] | None:
    if cursor is None:
        return None
    try:
        marker, row_id = cursors.decode(cursor, scope=scope).after
        return datetime.fromisoformat(str(marker)), UUID(str(row_id))
    except ValueError:
        raise KimokoError(ErrorCode.INVALID_CURSOR) from None


def _without_reason(details: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in details.items() if key != _REASON}


class PublicationQueryService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        cursors: CursorCodec,
        *,
        portal_url: str | None,
    ) -> None:
        self._sessions = sessions
        self._cursors = cursors
        self._portal_url = portal_url

    async def list(
        self,
        policy: AccessPolicy,
        *,
        document_id: UUID | None,
        state: PublicationState | None,
        limit: int,
        cursor: str | None,
    ) -> PublicationListPage:
        organization_id = policy.context.organization_id
        user_id = policy.context.user_id
        if organization_id is None or user_id is None:
            raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)  # as `GET /publication-requests`
        scope = query_scope(
            "publications",
            org=str(organization_id),
            user=str(user_id),
            document=None if document_id is None else str(document_id),
            state=None if state is None else state.value,
        )
        after = _after(self._cursors, cursor, scope)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            rows = await reads.list_publications(
                uow.session,
                organization_id,
                readable_document_ids(policy),
                document_id=document_id,
                state=state,
                after=after,
                limit=limit + 1,
            )
            slug = await self._org_slug(uow, organization_id) if rows else None
        items, more = rows[:limit], len(rows) > limit
        next_cursor = None
        if more:
            last = items[-1]
            position = CursorPosition(scope, (last.published_at.isoformat(), str(last.id)))
            next_cursor = self._cursors.encode(position)
        return PublicationListPage(
            [PublicationSummary(row, _public_url(self._portal_url, slug, row)) for row in items],
            next_cursor,
        )

    async def get(self, policy: AccessPolicy, publication_id: UUID) -> PublicationDetail:
        organization_id, _ = _member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            row = await self._readable(uow, policy, organization_id, publication_id)
            document = await read_publishable_document(uow, policy, row.document_id)
            pages = await reads.published_page_rows(uow.session, organization_id, row.id)
            slug = await self._org_slug(uow, organization_id)
        target = document.target
        live = row.state in (PublicationState.PUBLISHED, PublicationState.SUSPENDED)
        can = PublicationActions(
            # The change of the options (E12.1c2): `publication.authorize`, in force only.
            update=live and policy.can(Permission.PUBLICATION_AUTHORIZE, target),
            withdraw=can_move(row.state, PublicationState.WITHDRAWN)
            and policy.can(Permission.PUBLICATION_WITHDRAW, target),
            suspend=can_move(row.state, PublicationState.SUSPENDED)
            and policy.can(Permission.PUBLICATION_SUSPEND, target),
            resume=row.state is PublicationState.SUSPENDED
            and policy.can(Permission.PUBLICATION_SUSPEND, target),
        )
        return PublicationDetail(row, _public_url(self._portal_url, slug, row), pages, can)

    async def history(
        self, policy: AccessPolicy, publication_id: UUID, *, limit: int, cursor: str | None
    ) -> HistoryPage:
        organization_id, user_id = _member(policy)
        scope = query_scope(
            "publication-history",
            org=str(organization_id),
            user=str(user_id),
            publication=str(publication_id),
        )
        after = _after(self._cursors, cursor, scope)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            row = await self._readable(uow, policy, organization_id, publication_id)
            document = await read_publishable_document(uow, policy, row.document_id)
            entries = await reads.history_page(
                uow.session, organization_id, row.id, after=after, limit=limit + 1
            )
        shows_reason = policy.can(Permission.PUBLICATION_AUTHORIZE, document.target)
        items = [
            entry
            if shows_reason
            else HistoryEntry(
                entry.id,
                entry.event,
                entry.actor_id,
                entry.occurred_at,
                _without_reason(entry.details),
            )
            for entry in entries[:limit]
        ]
        next_cursor = None
        if len(entries) > limit:
            last = items[-1]
            position = CursorPosition(scope, (last.occurred_at.isoformat(), str(last.id)))
            next_cursor = self._cursors.encode(position)
        return HistoryPage(items, next_cursor)

    # --- Internals -----------------------------------------------------------------------

    @staticmethod
    async def _readable(
        uow: UnitOfWork, policy: AccessPolicy, organization_id: UUID, publication_id: UUID
    ) -> PublicationRow:
        row = await reads.read_publication_row(
            uow.session, organization_id, readable_document_ids(policy), publication_id
        )
        if row is None:
            raise NotFoundError()
        return row

    @staticmethod
    async def _org_slug(uow: UnitOfWork, organization_id: UUID) -> str | None:
        brief = await organization_brief(uow, organization_id)
        return None if brief is None else brief.slug


def _member(policy: AccessPolicy) -> tuple[UUID, UUID]:
    """An organisation context and a member, else `404` (nothing to read, INV-5)."""
    organization_id = policy.context.organization_id
    user_id = policy.context.user_id
    if organization_id is None or user_id is None:
        raise NotFoundError()
    return organization_id, user_id
