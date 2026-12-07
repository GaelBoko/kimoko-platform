"""Sources through the real private application (E4.5a; R18, H-34, SEC-03, API-03, INV-1, INV-7).

Canary: the reference of a source cited in Ben's draft must not appear in anything given to a
member who may not see that draft.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_blocks_api import _call, _draft, _journal, _text
from tests.integration.documents.test_pages_api import (
    _add,
    _document,
    _invite,
    _mark_archived,
    _page,
)
from tests.integration.identity.test_me_api import ORG_B, ORG_C

pytestmark = pytest.mark.docker

CANARY = "canari-e45-source-privee"


def _source(reference: str = "Ouvrage, 1998", **more: object) -> dict[str, Any]:
    return {"source_type": "book", "reference_text": reference} | more


async def _cite(
    client: httpx.AsyncClient,
    block_id: str,
    etag: str | None,
    *,
    subject: str = "sub-ben",
    **body: object,
) -> httpx.Response:
    return await _call(
        client, "POST", f"/blocks/{block_id}/sources", etag, subject=subject, body=body
    )


async def _cited_draft(client: httpx.AsyncClient) -> tuple[str, str, str, str]:
    """(document, page, block, source) of a draft of Ben citing the canary."""
    document_id, page, etag = await _draft(client, _text("Récit"))
    block_id = page["blocks"][0]["id"]
    cited = await _cite(client, block_id, etag, source=_source(CANARY), locator="p. 4")
    assert cited.status_code == 201, cited.text
    return document_id, page["id"], block_id, cited.json()["id"]


async def test_a_block_cites_a_source_and_the_page_changes(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    _, page, etag = await _draft(client, _text("Récit"))
    block_id = page["blocks"][0]["id"]
    assert page["blocks"][0]["unsourced"] is True

    cited = await _cite(
        client,
        block_id,
        etag,
        source=_source("Entretien, 2025", url="https://example.org/entretien"),
        locator="min. 12:30",
    )
    assert cited.status_code == 201, cited.text
    assert cited.headers["ETag"] != etag
    assert cited.json()["type_confirmed"] is False

    read = await _page(client, page["id"])
    block = read.json()["blocks"][0]
    assert block["unsourced"] is False
    assert [(s["reference_text"], s["locator"]) for s in block["sources"]] == [
        ("Entretien, 2025", "min. 12:30")
    ]
    assert read.headers["ETag"] == cited.headers["ETag"]
    updated = await _journal(kimoko_postgres_at_head, "PAGE_DRAFT_UPDATED")
    assert updated[-1]["change"] == "source_linked"
    journal = await _journal(kimoko_postgres_at_head, "SOURCE_CREATED")
    assert journal == [{"source_type": "book"}]

    stale = await _cite(client, block_id, etag, source=_source())
    assert stale.status_code == 412
    path = f"/blocks/{block_id}/sources/{cited.json()['id']}"
    removed = await _call(client, "DELETE", path, cited.headers["ETag"])
    assert removed.status_code == 204, removed.text
    assert (await _page(client, page["id"])).json()["blocks"][0]["unsourced"] is True
    again = await _call(client, "DELETE", path, removed.headers["ETag"])
    assert again.status_code == 404
    # The source stays with its creator.
    kept = await _call(client, "GET", f"/sources/{cited.json()['id']}")
    assert kept.status_code == 200


async def test_an_existing_source_is_cited_once(client: httpx.AsyncClient, people: dict[str, UUID]):
    created = await _call(client, "POST", "/sources", body=_source(), key=str(new_id()))
    assert created.status_code == 201, created.text
    _, page, etag = await _draft(client, _text("Récit"))
    block_id = page["blocks"][0]["id"]

    for body in ({}, {"source_id": created.json()["id"], "source": _source()}):
        refused = await _cite(client, block_id, etag, **body)
        assert refused.status_code == 422, refused.text
    unknown = await _cite(client, block_id, etag, source_id=str(new_id()))
    assert unknown.json()["errors"][0]["code"] == "UNKNOWN_SOURCE"

    cited = await _cite(client, block_id, etag, source_id=created.json()["id"])
    assert cited.status_code == 201, cited.text
    twice = await _cite(client, block_id, cited.headers["ETag"], source_id=created.json()["id"])
    assert twice.json()["errors"][0]["code"] == "ALREADY_LINKED"


async def test_a_source_of_a_draft_is_hidden_from_others(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    """H-34: another author, an archivist, an administrator and another organisation."""
    _, _, _, source_id = await _cited_draft(client)

    for subject, org in (
        ("sub-ada", ORG_B),
        ("sub-cleo+mfa", ORG_B),
        ("sub-dan+mfa", ORG_B),
        ("sub-eve", ORG_B),
        ("sub-fay", ORG_C),
    ):
        listed = await _call(client, "GET", "/sources", subject=subject, org=org)
        assert listed.status_code == 200, (subject, listed.text)
        assert CANARY not in listed.text, subject
        found = await _call(client, "GET", f"/sources?q={CANARY}", subject=subject, org=org)
        assert found.json()["items"] == [], subject
        one = await _call(client, "GET", f"/sources/{source_id}", subject=subject, org=org)
        assert one.status_code == 404, subject
        assert CANARY not in one.text

    # Ada cannot cite it by guessing its identifier.
    _, page, etag = await _draft_of(client, "sub-ada")
    stolen = await _cite(client, page, etag, subject="sub-ada", source_id=source_id)
    assert stolen.json()["errors"][0]["code"] == "UNKNOWN_SOURCE"
    assert CANARY not in stolen.text

    mine = await _call(client, "GET", f"/sources?q={CANARY}&type=book")
    assert [s["id"] for s in mine.json()["items"]] == [source_id]


async def _draft_of(client: httpx.AsyncClient, subject: str) -> tuple[str, str, str]:
    """(document, block, page ETag) of a draft of `subject`."""
    document_id = await _document(client, subject)
    created = await _add(client, document_id, subject, blocks=[_text("Autre")])
    assert created.status_code == 201, created.text
    return document_id, created.json()["blocks"][0]["id"], created.headers["ETag"]


async def test_a_guest_cites_and_a_reader_of_the_draft_sees(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    document_id, page_id, block_id, source_id = await _cited_draft(client)
    outsider = await _cite(client, block_id, '"x"', subject="sub-eve", source=_source())
    assert outsider.status_code == 404
    refused = await _call(client, "POST", "/sources", subject="sub-eve", body=_source())
    assert refused.status_code == 403

    await _invite(kimoko_postgres_at_head, document_id, people["sub-eve"], people["sub-ben"])
    read = await _page(client, page_id, "sub-eve")
    assert read.json()["blocks"][0]["sources"][0]["reference_text"] == CANARY
    added = await _cite(
        client,
        block_id,
        read.headers["ETag"],
        subject="sub-eve",
        source=_source("Note de terrain"),
    )
    assert added.status_code == 201, added.text
    seen = await _call(client, "GET", f"/sources/{source_id}", subject="sub-eve")
    assert seen.status_code == 200


async def test_the_archivist_confirms_the_type_once_the_page_is_archived(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    document_id, page_id, block_id, source_id = await _cited_draft(client)
    path = f"/sources/{source_id}/confirm-type"
    body = {"source_type": "oral_source"}
    # The author reads the source but does not confirm its type.
    assert (await _call(client, "POST", path, body=body)).status_code == 403
    hidden = await _call(client, "POST", path, subject="sub-cleo+mfa", body=body)
    assert hidden.status_code == 404

    await _mark_archived(kimoko_postgres_at_head, document_id, page_id, people["sub-ben"])
    confirmed = await _call(client, "POST", path, subject="sub-cleo+mfa", body=body)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["type_confirmed"] is True
    assert confirmed.json()["source_type"] == "oral_source"
    journal = await _journal(kimoko_postgres_at_head, "SOURCE_TYPE_CONFIRMED")
    assert journal == [{"source_type": "oral_source", "previous": "book"}]

    # INV-1: the citations of an archived page do not change.
    etag = (await _page(client, page_id)).headers["ETag"]
    sealed = await _cite(client, block_id, etag, source=_source())
    assert sealed.json()["code"] == "PAGE_SEALED"
    unlink = await _call(client, "DELETE", f"/blocks/{block_id}/sources/{source_id}", etag)
    assert unlink.json()["code"] == "PAGE_SEALED"


async def test_a_source_points_to_a_readable_archived_page(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    """INV-7 and SEC-03: the target is checked at creation and hidden from who cannot read it."""
    pg = kimoko_postgres_at_head
    document_id, page, _ = await _draft(client, _text("Cible"), internal_visibility="restricted")
    target = _source("Page interne", archived_page_id=page["id"])

    draft = await _call(client, "POST", "/sources", body=target)
    assert draft.json()["code"] == "SOURCE_PAGE_NOT_ARCHIVED"
    unreadable = await _call(client, "POST", "/sources", subject="sub-ada", body=target)
    assert unreadable.json()["errors"][0]["code"] == "UNKNOWN_PAGE"

    await _mark_archived(pg, document_id, page["id"], people["sub-ben"])
    created = await _call(client, "POST", "/sources", body=target)
    assert created.status_code == 201, created.text
    assert created.json()["archived_page"] == {"document_id": document_id, "number": 1}
    assert created.json()["archived_page_hidden"] is False

    # Ada cites it from a document of her own once she may see the source, not its target.
    other, block_page, _ = await _draft(client, _text("Reprise"))
    block_id = block_page["blocks"][0]["id"]
    etag = (await _page(client, block_page["id"])).headers["ETag"]
    assert (await _cite(client, block_id, etag, source_id=created.json()["id"])).status_code == 201
    await _mark_archived(pg, other, block_page["id"], people["sub-ben"])

    seen = await _call(client, "GET", f"/sources/{created.json()['id']}", subject="sub-ada")
    assert seen.status_code == 200, seen.text
    assert seen.json()["archived_page"] is None
    assert seen.json()["archived_page_hidden"] is True
    assert document_id not in seen.text


async def test_the_search_is_paginated(client: httpx.AsyncClient, people: dict[str, UUID]):
    for number in range(3):
        assert (
            await _call(client, "POST", "/sources", body=_source(f"Réf {number}"))
        ).status_code == 201
    first = await _call(client, "GET", "/sources?limit=2")
    rest = await _call(client, "GET", f"/sources?limit=2&cursor={first.json()['next_cursor']}")
    names = [s["reference_text"] for s in first.json()["items"] + rest.json()["items"]]
    assert names == ["Réf 2", "Réf 1", "Réf 0"]
    assert rest.json()["next_cursor"] is None
