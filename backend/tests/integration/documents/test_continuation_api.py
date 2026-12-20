"""The "suite" link through the real API (E8.4; DOM-02, H-10, INV-4, INV-9, DB-23).

Ben and Ada are authors of organisation B. A document in construction is read by its author only
(R1): the canary is the title of Ada's hidden document, which must reach Ben nowhere.
"""

from __future__ import annotations

import asyncio
from uuid import UUID

import httpx
import pytest

from kimoko.main_api import PREFIX
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.sealed_documents import seal_document_as_owner
from tests.integration.documents.test_documents_api import _create, _get, _owner_sql
from tests.integration.identity.test_me_api import ORG_B, _headers

pytestmark = pytest.mark.docker

CANARY = "canari-e84-suite-cachee"


async def _doc(client: httpx.AsyncClient, title: str, subject: str = "sub-ben", **body: object):
    response = await _create(client, subject, title=title, **body)
    assert response.status_code == 201, response.text
    return response.json()


async def _patch(
    client: httpx.AsyncClient, document: str, body: dict[str, object], subject="sub-ben"
):
    etag = (await _get(client, document, subject)).headers["etag"]
    return await client.patch(
        f"{PREFIX}/documents/{document}",
        json=body,
        headers=_headers(subject, ORG_B) | {"If-Match": etag},
    )


def _cycle(response: httpx.Response) -> None:
    assert response.status_code == 422, response.text
    problem = response.json()
    assert problem["code"] == "VALIDATION_ERROR"
    assert [(f["field"], f["code"]) for f in problem["errors"]] == [
        ("continues_document_id", "CYCLE")
    ]


async def test_a_loop_is_refused_whatever_its_length(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    one, two, three = [await _doc(client, f"Tome {n}") for n in (1, 2, 3)]
    _cycle(await _patch(client, one["id"], {"continues_document_id": one["id"]}))  # itself
    assert (
        await _patch(client, two["id"], {"continues_document_id": one["id"]})
    ).status_code == 200
    _cycle(await _patch(client, one["id"], {"continues_document_id": two["id"]}))  # a loop of two
    assert (
        await _patch(client, three["id"], {"continues_document_id": two["id"]})
    ).status_code == 200
    _cycle(await _patch(client, one["id"], {"continues_document_id": three["id"]}))  # of three
    cleared = await _patch(client, two["id"], {"continues_document_id": None})
    assert cleared.status_code == 200  # a link can always be removed
    assert (
        await _patch(client, one["id"], {"continues_document_id": three["id"]})
    ).status_code == 200


async def test_a_loop_through_a_document_the_author_cannot_read_is_still_refused(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    first, second = await _doc(client, "A1"), await _doc(client, "A2")
    hidden = await _doc(client, CANARY, "sub-ada")
    # Written as the owner: A1 continues the hidden H, H continues A2 (a line so far).
    await _owner_sql(
        kimoko_postgres_at_head, ORG_B,
        "UPDATE app.document SET continues_document_id = $2 WHERE id = $1",
        UUID(first["id"]), UUID(hidden["id"]),
    )  # fmt: skip
    await _owner_sql(
        kimoko_postgres_at_head, ORG_B,
        "UPDATE app.document SET continues_document_id = $2 WHERE id = $1",
        UUID(hidden["id"]), UUID(second["id"]),
    )  # fmt: skip
    refused = await _patch(client, second["id"], {"continues_document_id": first["id"]})
    _cycle(refused)
    assert CANARY not in refused.text


async def test_two_concurrent_edits_cannot_close_a_loop(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    one, two = await _doc(client, "Course 1"), await _doc(client, "Course 2")
    etags = {d["id"]: (await _get(client, d["id"], "sub-ben")).headers["etag"] for d in (one, two)}

    def edit(document: dict[str, str], target: dict[str, str]):
        return client.patch(
            f"{PREFIX}/documents/{document['id']}",
            json={"continues_document_id": target["id"]},
            headers=_headers("sub-ben", ORG_B) | {"If-Match": etags[document["id"]]},
        )

    answers = await asyncio.gather(edit(one, two), edit(two, one))
    assert sorted(a.status_code for a in answers) == [200, 422]
    refused = next(a for a in answers if a.status_code == 422)
    _cycle(refused)


async def test_the_detail_reads_the_chain_both_ways(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    first = await _doc(client, "Tome 1")
    second = await _doc(client, "Tome 2", continues_document_id=first["id"])
    third = await _doc(client, "Tome 2 bis", continues_document_id=first["id"])
    head = (await _get(client, first["id"], "sub-ben")).json()
    assert head["continues"] is None
    assert [(d["id"], d["title"], d["state"]) for d in head["followed_by"]] == [
        (second["id"], "Tome 2", "in_construction"),
        (third["id"], "Tome 2 bis", "in_construction"),
    ]  # several continuations, oldest first
    assert set(head["followed_by"][0]) == {"id", "slug", "title", "state"}
    tail = (await _get(client, second["id"], "sub-ben")).json()
    assert tail["continues"] == {
        "id": first["id"], "slug": first["slug"], "title": "Tome 1", "state": "in_construction",
    }  # fmt: skip
    assert tail["continues_document_id"] == first["id"]
    assert tail["followed_by"] == []


async def test_a_hidden_document_never_shows_in_the_chain_of_another(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    """Canary (INV-4, INV-9): Ada's document in construction continues Ben's and Ben's continues
    one of Ada's; neither title reaches the other, not even in a list or a count."""
    bens = await _doc(client, "Fonds de Ben")
    adas = await _doc(client, CANARY, "sub-ada")
    await _owner_sql(
        kimoko_postgres_at_head, ORG_B,
        "UPDATE app.document SET continues_document_id = $2 WHERE id = $1",
        UUID(adas["id"]), UUID(bens["id"]),
    )  # fmt: skip
    seen_by_ben = await _get(client, bens["id"], "sub-ben")
    assert seen_by_ben.json()["followed_by"] == []
    assert CANARY not in seen_by_ben.text
    seen_by_ada = await _get(client, adas["id"], "sub-ada")
    assert seen_by_ada.json()["continues"] is None  # Ben's draft is not hers
    assert "Fonds de Ben" not in seen_by_ada.text
    assert [
        d["title"] for d in (await _get(client, adas["id"], "sub-ada")).json()["followed_by"]
    ] == []


async def test_a_sealed_document_can_be_continued_but_its_own_link_is_frozen(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    sealed, other = await _doc(client, "Scellé"), await _doc(client, "Autre")
    await seal_document_as_owner(
        kimoko_postgres_at_head, ORG_B, UUID(sealed["id"]), people["sub-ben"]
    )
    suite = await _doc(client, "Suite du scellé", continues_document_id=sealed["id"])  # allowed
    detail = (await _get(client, sealed["id"], "sub-ben")).json()
    assert [d["id"] for d in detail["followed_by"]] == [suite["id"]]
    frozen = await _patch(client, sealed["id"], {"continues_document_id": other["id"]})
    assert (frozen.status_code, frozen.json()["code"]) == (409, "DOCUMENT_SEALED")
    assert (await _patch(client, suite["id"], {"title": "Suite"})).status_code == 200
