"""`GET /api/v1/search` (E9.2; P10; INV-4, INV-5, INV-9, R1, R21, DEP-10, SEC-06).

The rights themselves are tested on the backend (`test_postgres_fts_backend.py`); here the HTTP
contract: shape, citation, cursor, errors, and that the words searched reach no log and no journal.
"""

from __future__ import annotations

import io
import json
import logging
import re
from collections.abc import Iterator
from uuid import UUID

import httpx
import pytest
import structlog

from kimoko.core.observability import configure_logging
from kimoko.main_api import PREFIX
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.search.test_postgres_fts_backend import _document, _page

pytestmark = pytest.mark.docker

WORD = "canarie9"


async def _search(
    client: httpx.AsyncClient,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    language: str | None = None,
    **query: object,
) -> httpx.Response:
    headers = _headers(subject, org) | ({} if language is None else {"Accept-Language": language})
    return await client.get(f"{PREFIX}/search", params=query, headers=headers)


async def test_a_search_answers_with_snippet_highlights_and_citation(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    fonds = await _document(client, "Mouyondzi")
    page = await _page(
        client, kimoko_postgres_at_head, fonds, people["sub-ben"], "Le marché",
        "Le marché se tenait chaque samedi.",
    )  # fmt: skip

    answer = await _search(client, q="marché")

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["next_cursor"] is None
    assert body["total_estimate"] == 1
    (hit,) = body["items"]
    assert hit["page_id"] == page
    assert hit["document"] == {"id": fonds, "title": "Mouyondzi"}
    assert (hit["page_number"], hit["page_state"], hit["page_title"]) == (
        1,
        "archived",
        "Le marché",
    )
    assert "<mark>marché</mark> se tenait chaque samedi" in hit["snippet"]
    assert [(h["word_start"], h["word_end"]) for h in hit["highlights"]] == [(1, 2)]
    assert re.fullmatch(r"Mouyondzi, page 1, archivée le \d\d/\d\d/\d{4}", hit["citation"]["text"])
    assert hit["citation"]["public_identifier"] is None
    assert isinstance(hit["score"], float)


async def test_the_citation_follows_the_language_of_the_request(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    fonds = await _document(client, "Mouyondzi")
    await _page(client, kimoko_postgres_at_head, fonds, people["sub-ben"], "P", "le fleuve")

    answer = await _search(client, language="en", q="fleuve")

    assert re.search(r"\d{4}-\d\d-\d\d", answer.json()["items"][0]["citation"]["text"])


async def test_a_draft_has_no_number_and_no_citation_and_is_the_authors_only(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    fonds = await _document(client)
    await _page(client, kimoko_postgres_at_head, fonds, None, "Brouillon", f"{WORD} brouillon")

    mine = await _search(client, q=WORD, state="draft")
    (hit,) = mine.json()["items"]
    assert (hit["page_number"], hit["page_state"], hit["citation"]) == (None, "draft", None)
    for state in ("draft", "all", "archived"):
        other = await _search(client, "sub-ada", q=WORD, state=state)
        assert other.status_code == 200
        assert other.json() == {"items": [], "next_cursor": None, "total_estimate": 0}
        assert WORD not in other.text
    # An archivist or an administrator needs the second factor first (SEC-01): nothing is read.
    for subject in ("sub-cleo", "sub-dan"):
        asked = await _search(client, subject, q=WORD, state="all")
        assert (asked.status_code, asked.json()["code"]) == (403, "MFA_REQUIRED")
        assert WORD not in asked.text


async def test_nothing_comes_from_another_organisation(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    fonds = await _document(client)
    await _page(client, kimoko_postgres_at_head, fonds, people["sub-ben"], "P", f"{WORD} archivé")

    fay = await _search(client, "sub-fay", ORG_C, q=WORD, state="all")

    assert fay.json() == {"items": [], "next_cursor": None, "total_estimate": 0}
    assert WORD not in fay.text
    assert (await _search(client, q=WORD)).json()["total_estimate"] == 1


async def test_the_cursor_walks_the_results_and_is_bound_to_its_query_and_its_owner(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    fonds = await _document(client)
    for i in range(5):
        await _page(
            client, kimoko_postgres_at_head, fonds, people["sub-ben"], f"P{i}", "port " * (i + 1)
        )

    walked: list[str] = []
    cursor: str | None = None
    for _ in range(10):
        extra = {} if cursor is None else {"cursor": cursor}
        body = (await _search(client, q="port", limit=2, **extra)).json()
        assert body["total_estimate"] == 5
        walked += [item["page_id"] for item in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert len(walked) == len(set(walked)) == 5

    first = (await _search(client, q="port", limit=2)).json()["next_cursor"]
    assert (await _search(client, q="autre", limit=2, cursor=first)).status_code == 400
    assert (await _search(client, "sub-ada", q="port", limit=2, cursor=first)).status_code == 400
    assert (await _search(client, q="port", limit=2, cursor="x.y")).status_code == 400


@pytest.mark.parametrize(
    ("query", "field"),
    [
        ({}, "q"),
        ({"q": "   "}, "q"),
        ({"q": "x" * 201}, "q"),
        ({"q": "a", "limit": 0}, "limit"),
        ({"q": "a", "limit": 101}, "limit"),
        ({"q": "a", "state": "tout"}, "state"),
        ({"q": "a", "type": "video"}, "type"),
        ({"q": "a", "from": "2020-02-01", "to": "2020-01-01"}, "from"),
        ({"q": "a", "from": "hier"}, "from"),
        ({"q": "a", "document_id": "nope"}, "document_id"),
    ],
)
async def test_an_invalid_query_is_refused(
    client: httpx.AsyncClient, people: dict[str, UUID], query: dict[str, object], field: str
):
    refused = await _search(client, **query)

    assert refused.status_code == 422, refused.text
    body = refused.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert [e["field"] for e in body["errors"]] == [field]


async def test_a_search_without_token_is_refused(client: httpx.AsyncClient):
    assert (await client.get(f"{PREFIX}/search", params={"q": "a"})).status_code == 401


@pytest.fixture
def json_logs() -> Iterator[io.StringIO]:
    stream = io.StringIO()
    configure_logging("api-test", level="INFO", strict=False, stream=stream)
    yield stream
    structlog.reset_defaults()
    logging.getLogger().handlers.clear()


async def test_the_words_searched_reach_no_log_and_no_journal(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    json_logs: io.StringIO,
):
    fonds = await _document(client)
    await _page(client, kimoko_postgres_at_head, fonds, people["sub-ben"], "P", f"{WORD} texte")
    journal = "SELECT count(*), coalesce(string_agg(details::text, ''), '') FROM app.audit_log"

    async def audit() -> tuple[int, str]:
        conn = await owner_connection(kimoko_postgres_at_head)
        try:
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
                count, details = await conn.fetchrow(journal)
                return count, details
        finally:
            await conn.close()

    before = await audit()
    found = await _search(client, q=WORD, state="all")
    missing = await _search(client, q=f"{WORD}zzz")
    refused = await _search(client, q=WORD, limit=0)

    assert found.json()["total_estimate"] == 1
    assert missing.json()["total_estimate"] == 0
    assert refused.status_code == 422
    logs = [json.loads(line) for line in json_logs.getvalue().splitlines() if line]
    assert any(line.get("event") == "http_request" for line in logs)  # the log exists…
    assert WORD not in json.dumps(logs)  # …and holds no search term (DEP-10, SEC-06)
    assert any(line.get("path") == f"{PREFIX}/search" for line in logs)
    after = await audit()
    assert after == before  # a search is no operation of the journal
    assert WORD not in after[1]
