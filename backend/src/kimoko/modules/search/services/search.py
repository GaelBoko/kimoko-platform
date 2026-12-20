"""`GET /search` (API_SPECIFICATION.md §9.10, E9.2; P10): cursor, citation, no journal.

A read: nothing is journalled and the query is never logged (SEC-06, DEP-10). The cursor is bound
to the organisation, the caller, the query and its filters (`INVALID_CURSOR` otherwise); the rights
are the backend's, inside its query (INV-4).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.core.pagination import CursorCodec, CursorPosition, query_scope
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.api import citation_text
from kimoko.modules.search.domain.model import (
    RankPosition,
    SearchFilters,
    SearchHit,
    SearchPage,
    SearchRequest,
    validate_text,
)
from kimoko.modules.search.services.backend import SearchBackend

__all__ = ["Answer", "SearchService"]

_ENDPOINT = "GET /search"


@dataclass(frozen=True, slots=True)
class Answer:
    page: SearchPage
    citations: dict[UUID, str]  # by page id, archived pages only
    next_cursor: str | None


class SearchService:
    def __init__(self, backend: SearchBackend, cursors: CursorCodec) -> None:
        self._backend = backend
        self._cursors = cursors

    async def search(
        self,
        policy: AccessPolicy,
        text: str,
        filters: SearchFilters,
        *,
        limit: int,
        cursor: str | None,
        locale: str,
    ) -> Answer:
        text = validate_text(text)
        if filters.date_from and filters.date_to and filters.date_from > filters.date_to:
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("from", "INVALID", "invalid")]
            )
        context = policy.context
        scope = query_scope(
            _ENDPOINT,
            org=str(context.organization_id), user=str(context.user_id), q=text,
            document=None if filters.document_id is None else str(filters.document_id),
            start=None if filters.date_from is None else filters.date_from.isoformat(),
            end=None if filters.date_to is None else filters.date_to.isoformat(),
            type=None if filters.block_type is None else filters.block_type.value,
            state=filters.state.value,
        )  # fmt: skip
        after = None
        if cursor is not None:
            after = _position(self._cursors.decode(cursor, scope=scope).after)
        page = await self._backend.search(SearchRequest(text, filters, limit, after), policy)
        next_cursor = None
        if page.next_after is not None:
            position = (page.next_after.score, str(page.next_after.page_id))
            next_cursor = self._cursors.encode(CursorPosition(scope, position))
        return Answer(page, _citations(page.items, locale), next_cursor)


def _citations(items: tuple[SearchHit, ...], locale: str) -> dict[UUID, str]:
    return {
        hit.page_id: citation_text(
            hit.archived_at, title=hit.document_title, number=hit.page_number, locale=locale
        )
        for hit in items
        if hit.archived_at is not None and hit.page_number is not None
    }


def _position(after: tuple[object, ...]) -> RankPosition:
    try:
        score, page_id = after
        if not isinstance(score, float | int) or not isinstance(page_id, str):
            raise ValueError
        return RankPosition(float(score), UUID(page_id))
    except ValueError:  # a signed cursor of another shape: refuse it like a forged one
        raise KimokoError(ErrorCode.INVALID_CURSOR) from None
