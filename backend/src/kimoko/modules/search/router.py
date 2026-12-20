"""`GET /search` (API_SPECIFICATION.md §9.10). No rule and no rights check here (CLAUDE.md §7.2):
the backend applies `AccessPolicy` inside its query."""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import i18n
from kimoko.core.pagination import MAX_SEARCH_LIMIT, CursorCodec, clamp_limit, cursor_codec
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.api import CitationOut
from kimoko.modules.identity.api import access_policy, database_sessions
from kimoko.modules.search.domain.model import BlockKind, SearchFilters, SearchState
from kimoko.modules.search.schemas import HighlightOut, SearchDocumentOut, SearchHitOut, SearchOut
from kimoko.modules.search.services.postgres_fts import PostgresFtsBackend
from kimoko.modules.search.services.search import SearchService

router = APIRouter(tags=["search"])

Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)]
Policy = Annotated[AccessPolicy, Depends(access_policy)]
Cursors = Annotated[CursorCodec, Depends(cursor_codec)]


@router.get(
    "/search",
    response_model=SearchOut,
    summary="Rechercher dans mes archives (P10)",
    description="Plein texte sur les pages archivées auxquelles l'appelant a droit et, avec "
    "`state=draft` ou `all`, sur ses propres brouillons. Les droits sont appliqués dans la requête "
    "SQL, avant le classement, le comptage et la pagination : `total_estimate` compte seulement "
    "ce que l'appelant peut lire. `snippet` est du HTML assaini ne contenant que `<mark>`. "
    "`highlights` donne les plages de mots (fin exclue) du texte du bloc. Le texte de la requête "
    "n'est jamais journalisé.",
)
async def search(
    request: Request,
    policy: Policy,
    sessions: Sessions,
    cursors: Cursors,
    q: Annotated[str, Query()],
    document_id: Annotated[UUID | None, Query()] = None,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
    type: Annotated[BlockKind | None, Query()] = None,
    state: Annotated[SearchState, Query()] = SearchState.ARCHIVED,
    limit: Annotated[int | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> SearchOut:
    locale = i18n.negotiate_locale(request.headers.get("accept-language"))
    answer = await SearchService(PostgresFtsBackend(sessions), cursors).search(
        policy,
        q,
        SearchFilters(
            document_id=document_id, date_from=start, date_to=end, block_type=type, state=state
        ),
        limit=clamp_limit(limit, maximum=MAX_SEARCH_LIMIT),
        cursor=cursor,
        locale=locale,
    )
    return SearchOut(
        items=[
            SearchHitOut(
                page_id=hit.page_id,
                document=SearchDocumentOut(id=hit.document_id, title=hit.document_title),
                page_number=hit.page_number,
                page_state=hit.page_state,
                page_title=hit.page_title,
                snippet=hit.snippet,
                highlights=[
                    HighlightOut(block_id=h.block_id, word_start=h.word_start, word_end=h.word_end)
                    for h in hit.highlights
                ],
                score=hit.score,
                citation=(
                    CitationOut(text=answer.citations[hit.page_id], public_identifier=None)
                    if hit.page_id in answer.citations
                    else None
                ),
            )
            for hit in answer.page.items
        ],
        next_cursor=answer.next_cursor,
        total_estimate=answer.page.total_estimate,
    )
