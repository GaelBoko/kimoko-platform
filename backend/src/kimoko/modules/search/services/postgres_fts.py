"""`PostgresFtsBackend`: the private search on PostgreSQL (E9.1; ARCHITECTURE.md §14).

A read: nothing is journalled (the query text is a personal datum, never logged, SEC-06, DEP-10).
The rights come from `documents` as sub-selects of the one statement (INV-4, R21).
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import UnitOfWork
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.api import readable_document_ids, visible_draft_page_ids
from kimoko.modules.search.domain.model import (
    RankPosition,
    SearchHit,
    SearchPage,
    SearchRequest,
    highlights_of,
    render_snippet,
    validate_text,
)
from kimoko.modules.search.repositories import hits

__all__ = ["PostgresFtsBackend"]


class PostgresFtsBackend:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def search(self, request: SearchRequest, viewer: AccessPolicy) -> SearchPage:
        text = validate_text(request.text)
        context = viewer.context
        organization_id = context.organization_id
        if organization_id is None:  # no organisation, nothing to search in (INV-5)
            return SearchPage((), None, 0)
        after = request.after
        async with UnitOfWork(self._sessions, context.db_scope()) as uow:
            rows = await hits.search_hits(
                uow.session,
                organization_id,
                text,
                request.filters,
                readable=readable_document_ids(viewer),
                drafts=visible_draft_page_ids(viewer),
                after_score=None if after is None else after.score,
                after_page=None if after is None else after.page_id,
                limit=request.limit + 1,
            )
        shown = rows[: request.limit]
        items = tuple(
            SearchHit(
                page_id=row.page_id,
                document_id=row.document_id,
                document_title=row.document_title,
                page_state=row.page_state,
                page_number=row.page_number,
                page_title=row.page_title,
                archived_at=row.archived_at,
                block_id=row.block_id,
                snippet=render_snippet(row.snippet_marked),
                highlights=highlights_of(row.block_id, row.plain_text_marked),
                score=row.rank,
            )
            for row in shown
        )
        next_after = None
        if len(rows) > request.limit:
            last = shown[-1]
            next_after = RankPosition(last.rank, last.page_id)
        return SearchPage(items, next_after, rows[0].total if rows else 0)
