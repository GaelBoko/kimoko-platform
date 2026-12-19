"""`GET /documents/{id}/timeline` (E8.3; P8 on the private side; INV-4, INV-5, INV-9, H-21).

Archived pages only, dated by start then number, then undated by number in the same paginated
flow; `from`/`to` keep the dated pages whose period overlaps theirs. Pages are archived by SQL the
way the archiving does (counter first, then the page): the archiving itself is tested elsewhere.

Canary: the title of a dated draft reaches nobody through the timeline, not even its author.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_pages_api import _add, _document
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

DRAFT_CANARY = "canari-e83-brouillon-date"


def _date(start: str | None, end: str | None = None, precision: str = "day") -> dict[str, Any]:
    if start is None:
        return {"start": None, "end": None, "precision": "undated"}
    return {"start": start, "end": end, "precision": precision}


async def _archived(
    client: httpx.AsyncClient,
    pg: KimokoPostgres,
    document: str,
    user: UUID,
    title: str,
    date: dict[str, Any],
) -> str:
    """A draft of Ben, archived by SQL with the next number of its document."""
    created = await _add(client, document, title=title, date=date)
    assert created.status_code == 201, created.text
    page, archive = UUID(created.json()["id"]), new_id()
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            await conn.execute(
                "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role,"
                " media_type, size_bytes, sha256, encryption) VALUES ($1, $2, 'archive', $3,"
                " 'archival_rendition', 'application/pdf', 3, repeat('d', 64), 'page_dek')",
                archive, ORG_B, f"{ORG_B}/timeline-{archive}",
            )  # fmt: skip
            await conn.execute(
                "UPDATE app.document SET next_page_number = next_page_number + 1 WHERE id = $1",
                UUID(document),
            )
            await conn.execute(
                "UPDATE app.page SET state = 'archived', draft_position = NULL,"
                " number = (SELECT next_page_number - 1 FROM app.document WHERE id = $2),"
                " sealed_hash = repeat('e', 64), archived_at = now(), archived_by = $3,"
                " archival_file_id = $4 WHERE id = $1",
                page, UUID(document), user, archive,
            )  # fmt: skip
            await conn.execute(
                "UPDATE app.document SET state = 'archived' WHERE id = $1", UUID(document)
            )
    finally:
        await conn.close()
    return str(page)


async def _timeline(
    client: httpx.AsyncClient,
    document: str,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    **query: object,
) -> httpx.Response:
    return await client.get(
        f"{PREFIX}/documents/{document}/timeline", params=query, headers=_headers(subject, org)
    )


def _numbers(response: httpx.Response) -> list[int]:
    assert response.status_code == 200, response.text
    return [item["number"] for item in response.json()["items"]]


async def _fonds(
    client: httpx.AsyncClient, pg: KimokoPostgres, ben: UUID, **document: object
) -> str:
    """Six archived pages, archived out of date order, and a dated draft (the canary).

    By number: 1 on 1960-05-02; 2 the year 1959; 3 undated; 4 on 1959-01-01; 5 undated;
    6 the month of March 1958. Expected order: 6, 2, 4, 1, then 3, 5.
    """
    fonds = await _document(client, **document)
    for title, date in (
        ("Lettre", _date("1960-05-02")),
        ("Carnet", _date("1959-01-01", "1959-12-31", "year")),
        ("Sans date A", _date(None)),
        ("Note", _date("1959-01-01")),
        ("Sans date B", _date(None)),
        ("Registre", _date("1958-03-01", "1958-03-31", "month")),
    ):
        await _archived(client, pg, fonds, ben, title, date)
    draft = await _add(client, fonds, title=DRAFT_CANARY, date=_date("1957-06-01"))
    assert draft.status_code == 201, draft.text
    return fonds


async def test_dated_pages_by_start_then_number_then_undated_ones_and_never_a_draft(
    client: httpx.AsyncClient, kimoko_postgres_at_head: KimokoPostgres, people: dict[str, UUID]
):
    fonds = await _fonds(client, kimoko_postgres_at_head, people["sub-ben"])

    shown = await _timeline(client, fonds)

    assert _numbers(shown) == [6, 2, 4, 1, 3, 5]
    body = shown.json()
    assert body["next_cursor"] is None
    first = body["items"][0]
    assert (first["state"], first["title"], first["draft_position"]) == (
        "archived",
        "Registre",
        None,
    )
    assert first["date"] == {"start": "1958-03-01", "end": "1958-03-31", "precision": "month"}
    assert DRAFT_CANARY not in shown.text  # INV-9: not even for its author
    # Ada, another author, reads the archived pages of an `org` document (H-21), nothing more.
    seen = await _timeline(client, fonds, "sub-ada")
    assert _numbers(seen) == [6, 2, 4, 1, 3, 5]
    assert DRAFT_CANARY not in seen.text


async def test_a_period_keeps_the_dated_pages_that_overlap_it(
    client: httpx.AsyncClient, kimoko_postgres_at_head: KimokoPostgres, people: dict[str, UUID]
):
    fonds = await _fonds(client, kimoko_postgres_at_head, people["sub-ben"])

    # The year 1959 still runs on 1959-06-01; the note of 1959-01-01 is over.
    assert _numbers(await _timeline(client, fonds, **{"from": "1959-06-01"})) == [2, 1]
    assert _numbers(await _timeline(client, fonds, to="1959-01-01")) == [6, 2, 4]
    window = {"from": "1959-06-01", "to": "1959-06-30"}
    assert _numbers(await _timeline(client, fonds, **window)) == [2]
    same_day = {"from": "1960-05-02", "to": "1960-05-02"}
    assert _numbers(await _timeline(client, fonds, **same_day)) == [1]
    assert _numbers(await _timeline(client, fonds, **{"from": "1961-01-01"})) == []
    early = await _timeline(client, fonds, to="1957-12-31")
    assert _numbers(early) == []
    assert DRAFT_CANARY not in early.text


@pytest.mark.parametrize(
    ("query", "field"),
    [
        ({"from": "1960-01-01", "to": "1959-12-31"}, "from"),
        ({"from": "1959-13-01"}, "from"),
        ({"to": "hier"}, "to"),
        ({"limit": 0}, "limit"),
    ],
)
async def test_an_invalid_query_is_refused(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    query: dict[str, object],
    field: str,
):
    fonds = await _document(client)
    await _archived(client, kimoko_postgres_at_head, fonds, people["sub-ben"], "P", _date(None))

    refused = await _timeline(client, fonds, **query)

    assert refused.status_code == 422, refused.text
    body = refused.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert [e["field"] for e in body["errors"]] == [field]


@pytest.mark.parametrize("limit", [1, 2, 4, 5])
async def test_the_cursor_walks_through_both_groups(
    client: httpx.AsyncClient,
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    limit: int,
):
    fonds = await _fonds(client, kimoko_postgres_at_head, people["sub-ben"])
    walked: list[int] = []
    cursor: str | None = None
    for _ in range(10):
        query: dict[str, object] = {"limit": limit} | ({} if cursor is None else {"cursor": cursor})
        shown = await _timeline(client, fonds, **query)
        numbers = _numbers(shown)
        assert len(numbers) <= limit
        walked += numbers
        cursor = shown.json()["next_cursor"]
        if cursor is None:
            break
    assert walked == [6, 2, 4, 1, 3, 5]


async def test_a_cursor_serves_only_the_query_it_was_given_for(
    client: httpx.AsyncClient, kimoko_postgres_at_head: KimokoPostgres, people: dict[str, UUID]
):
    pg, ben = kimoko_postgres_at_head, people["sub-ben"]
    fonds = await _fonds(client, pg, ben)
    other = await _document(client)
    await _archived(client, pg, other, ben, "Autre", _date("1959-02-02"))
    await _archived(client, pg, other, ben, "Autre 2", _date("1959-02-03"))
    cursor = (await _timeline(client, fonds, limit=2)).json()["next_cursor"]
    assert cursor

    for document, subject, query in (
        (fonds, "sub-ben", {"from": "1950-01-01"}),  # another period
        (fonds, "sub-ada", {}),  # another reader
        (other, "sub-ben", {}),  # another document
    ):
        refused = await _timeline(client, document, subject, limit=2, cursor=cursor, **query)
        assert refused.status_code == 400, (document, subject, query)
        assert refused.json()["code"] == "INVALID_CURSOR"
    tampered = await _timeline(client, fonds, limit=2, cursor=cursor[:-2] + "xx")
    assert tampered.status_code == 400


async def test_an_unreadable_document_is_not_found(
    client: httpx.AsyncClient, kimoko_postgres_at_head: KimokoPostgres, people: dict[str, UUID]
):
    pg, ben = kimoko_postgres_at_head, people["sub-ben"]
    fonds = await _fonds(client, pg, ben)
    restricted = await _document(client, internal_visibility="restricted")
    await _archived(client, pg, restricted, ben, "Réservé", _date("1959-01-01"))

    # Another organisation (INV-5), and an unknown document, look alike.
    for document, subject, org in (
        (fonds, "sub-fay", ORG_C),
        (str(new_id()), "sub-ben", ORG_B),
        (restricted, "sub-ada", ORG_B),  # H-21: `restricted` stays with its author
    ):
        hidden = await _timeline(client, document, subject, org)
        assert hidden.status_code == 404, (document, subject)
        assert DRAFT_CANARY not in hidden.text
    assert _numbers(await _timeline(client, restricted)) == [1]
