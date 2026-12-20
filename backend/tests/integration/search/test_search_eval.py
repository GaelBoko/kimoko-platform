"""The search evaluation set against a real PostgreSQL (E9.4, ROAD-04, ADR 0056).

A fictitious corpus is archived the way the archiving does, then 50 queries are played by
its author.
The right page must be among the first five results for at least 90 % of the queries that expect
one, and a query without an answer returns nothing. Replay: `make eval-search`.
"""

from __future__ import annotations

from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.modules.search.api import PostgresFtsBackend, SearchState
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.search_eval.loader import load_corpus, load_queries
from tests.fixtures.search_eval.scoring import THRESHOLD, score
from tests.integration.search.test_postgres_fts_backend import _document, _find, _page, _viewer

pytestmark = pytest.mark.docker


async def test_the_right_page_is_in_the_first_five_for_nine_queries_out_of_ten(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    sessions: async_sessionmaker[AsyncSession],
):
    keys: dict[str, str] = {}  # page id -> key of the set
    for document in load_corpus():
        fonds = await _document(client, title=document.title)
        for page in document.pages:
            page_id = await _page(
                client, kimoko_postgres_at_head, fonds,
                people["sub-ben"] if page.archived else None, page.title, page.text,
            )  # fmt: skip
            keys[page_id] = page.key

    backend = PostgresFtsBackend(sessions)
    viewer = _viewer(people, "sub-ben")
    ranked: dict[str, list[str]] = {}
    for query in load_queries():
        found = await _find(backend, viewer, query.text, state=SearchState(query.state))
        ranked[query.id] = [keys[str(hit.page_id)] for hit in found.items]

    report = score(load_queries(), ranked)
    print("\n" + report.render())

    assert report.unanswerable_empty == report.unanswerable
    assert report.rate >= THRESHOLD, report.render()
