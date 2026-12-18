"""`/documents` through the real private application (E4.2; P1, R1, DOM-12, H-21, SEC-02, API-03).

Members of organisation B: Ben and Ada (authors), Cleo (archivist), Dan (org_admin), Eve (plain
member); Fay is an author of organisation C. Canary: the title of Ben's draft document must not
appear in anything another member gets.
"""

from __future__ import annotations

from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.sealed_documents import seal_document_as_owner
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

CANARY = "canari-e42-titre-prive"


async def _create(
    client: httpx.AsyncClient, subject: str = "sub-ben", org: UUID = ORG_B, **body: object
) -> httpx.Response:
    return await client.post(
        f"{PREFIX}/documents",
        json={"title": CANARY} | body,
        headers=_headers(subject, org) | {"Idempotency-Key": str(new_id())},
    )


async def _get(client: httpx.AsyncClient, document_id: str, subject: str, org: UUID = ORG_B):
    return await client.get(f"{PREFIX}/documents/{document_id}", headers=_headers(subject, org))


async def _list(client: httpx.AsyncClient, subject: str, org: UUID = ORG_B, **query: object):
    return await client.get(f"{PREFIX}/documents", params=query, headers=_headers(subject, org))


async def _owner_sql(pg: KimokoPostgres, org: UUID, sql: str, *args: object) -> None:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
            await conn.execute(sql, *args)
    finally:
        await conn.close()


# --- P1: creation -------------------------------------------------------------------------------


async def test_an_author_creates_a_document_in_construction(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    created = await _create(client, title="Le marché de 1958 !", description="Notes")
    assert created.status_code == 201
    body = created.json()
    assert (body["slug"], body["state"], body["internal_visibility"]) == (
        "le-marche-de-1958",
        "in_construction",
        "org",
    )
    assert body["author_id"] == str(people["sub-ben"])
    assert created.headers["etag"].startswith('"')

    second = await _create(client, title="Le marché de 1958 !")
    assert second.json()["slug"] == "le-marche-de-1958-2"
    detail = await _get(client, body["id"], "sub-ben")
    assert detail.status_code == 200
    assert detail.json()["pages"] == {"archived": 0, "drafts": 0}
    assert detail.json()["can"] == {
        "update": True,
        "invite": True,
        "archive_pages": True,
        "seal": False,
    }


async def test_the_slug_is_explicit_unique_and_well_formed(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    assert (await _create(client, slug="mouyondzi")).status_code == 201
    taken = await _create(client, slug="mouyondzi")
    assert (taken.status_code, taken.json()["code"]) == (409, "SLUG_TAKEN")
    for bad in ("Bad Slug", "a", "x" * 97, "é-accent"):
        refused = await _create(client, slug=bad)
        assert (refused.status_code, refused.json()["code"]) == (422, "VALIDATION_ERROR")
    # The same slug is free in another organisation.
    assert (await _create(client, "sub-fay", ORG_C, slug="mouyondzi")).status_code == 201


async def test_only_those_who_may_create_do_and_institutional_needs_a_steward(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    assert (await _create(client, "sub-eve")).status_code == 403
    assert (await _create(client, is_institutional=True)).status_code == 403  # an author
    assert (await _create(client, "sub-cleo+mfa", is_institutional=True)).status_code == 201
    unauthenticated = await client.post(f"{PREFIX}/documents", json={"title": "x"})
    assert unauthenticated.status_code == 401


async def test_the_same_idempotency_key_replays_the_same_document(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    headers = _headers("sub-ben", ORG_B) | {"Idempotency-Key": str(new_id())}
    first = await client.post(f"{PREFIX}/documents", json={"title": "Une fois"}, headers=headers)
    again = await client.post(f"{PREFIX}/documents", json={"title": "Une fois"}, headers=headers)
    assert (first.status_code, again.status_code) == (201, 201)
    assert first.json()["id"] == again.json()["id"]
    assert len((await _list(client, "sub-ben", mine="true")).json()["items"]) == 1


# --- R1, DOM-12: a document in construction is private to its author and guests -------------


async def test_nobody_but_the_author_and_guests_sees_a_document_in_construction(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    document = (await _create(client)).json()
    for subject in ("sub-ada", "sub-cleo+mfa", "sub-dan+mfa", "sub-eve"):
        listed = await _list(client, subject)
        assert listed.status_code == 200
        assert listed.json()["items"] == []
        assert CANARY not in listed.text
        refused = await _get(client, document["id"], subject)
        assert refused.status_code == 404
        assert CANARY not in refused.text
    assert (await _get(client, document["id"], "sub-fay", ORG_C)).status_code == 404  # no member

    # An active guest reads it but cannot edit it; a revoked guest no longer reads it (H-08).
    await _owner_sql(
        kimoko_postgres_at_head,
        ORG_B,
        "INSERT INTO app.document_member (document_id, organization_id, user_id, role_code,"
        " invited_by) VALUES ($1, $2, $3, 'guest_contributor', $4)",
        UUID(document["id"]),
        ORG_B,
        people["sub-ada"],
        people["sub-ben"],
    )
    seen = await _get(client, document["id"], "sub-ada")
    assert seen.status_code == 200
    assert seen.json()["can"] == {
        "update": False,
        "invite": False,
        "archive_pages": False,
        "seal": False,
    }
    assert [d["id"] for d in (await _list(client, "sub-ada")).json()["items"]] == [document["id"]]
    patch = await client.patch(
        f"{PREFIX}/documents/{document['id']}",
        json={"title": "Autre"},
        headers=_headers("sub-ada", ORG_B) | {"If-Match": seen.headers["etag"]},
    )
    assert patch.status_code == 403
    await _owner_sql(
        kimoko_postgres_at_head,
        ORG_B,
        "UPDATE app.document_member SET revoked_at = now() WHERE document_id = $1",
        UUID(document["id"]),
    )
    assert (await _get(client, document["id"], "sub-ada")).status_code == 404


# --- H-21, SEC-02: once a page is archived ------------------------------------------------------


async def test_an_archived_document_follows_its_internal_visibility(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    org_doc = (await _create(client, title="Fonds ouvert")).json()
    restricted = (
        await _create(client, title="Fonds restreint", internal_visibility="restricted")
    ).json()
    for document in (org_doc, restricted):
        # Archiving arrives with E5: the derived state is set here as the owner would after it.
        await _owner_sql(
            kimoko_postgres_at_head,
            ORG_B,
            "UPDATE app.document SET state = 'archived' WHERE id = $1",
            UUID(document["id"]),
        )
    expectations = {
        "sub-ada": (200, 404),  # another author: org only
        "sub-cleo+mfa": (200, 200),  # archivist: both
        "sub-dan+mfa": (200, 200),  # administrator: both
        "sub-eve": (404, 404),  # plain member: not even a reader
    }
    for subject, (open_status, restricted_status) in expectations.items():
        assert (await _get(client, org_doc["id"], subject)).status_code == open_status, subject
        assert (await _get(client, restricted["id"], subject)).status_code == restricted_status
    listed = {d["id"] for d in (await _list(client, "sub-ada")).json()["items"]}
    assert org_doc["id"] in listed
    assert restricted["id"] not in listed
    # The counts only reveal drafts to those who may see them (R1).
    assert (await _get(client, org_doc["id"], "sub-cleo+mfa")).json()["pages"]["drafts"] == 0


# --- Update: If-Match, slug, seal -----------------------------------------------------------------


async def test_a_patch_needs_the_current_version(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    created = await _create(client, title="Version")
    document_id, etag = created.json()["id"], created.headers["etag"]
    url = f"{PREFIX}/documents/{document_id}"
    base = _headers("sub-ben", ORG_B)

    missing = await client.patch(url, json={"title": "Un"}, headers=base)
    assert (missing.status_code, missing.json()["code"]) == (428, "PRECONDITION_REQUIRED")
    wrong = await client.patch(url, json={"title": "Un"}, headers=base | {"If-Match": '"x"'})
    assert (wrong.status_code, wrong.json()["code"]) == (412, "VERSION_CONFLICT")
    assert wrong.json()["server_version"] == etag

    done = await client.patch(
        url, json={"title": "Deux", "description": None}, headers=base | {"If-Match": etag}
    )
    assert done.status_code == 200
    assert done.json()["title"] == "Deux"
    assert done.headers["etag"] != etag
    # The second editor still holds the old version: 412 (two concurrent edits).
    late = await client.patch(url, json={"title": "Trois"}, headers=base | {"If-Match": etag})
    assert late.status_code == 412
    assert (await _get(client, document_id, "sub-ben")).json()["title"] == "Deux"
    unknown = await client.patch(url, json={"nope": 1}, headers=base | {"If-Match": etag})
    assert unknown.status_code == 422


async def test_only_the_author_edits_and_the_admin_edits_institutional_holdings(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    institutional = (await _create(client, "sub-cleo+mfa", is_institutional=True)).json()
    mine = (await _create(client, title="Mon fonds")).json()
    for document in (institutional, mine):
        await _owner_sql(
            kimoko_postgres_at_head,
            ORG_B,
            "UPDATE app.document SET state = 'archived' WHERE id = $1",
            UUID(document["id"]),
        )

    async def edit(subject: str, document: dict[str, object]) -> int:
        current = await _get(client, str(document["id"]), subject)
        return (
            await client.patch(
                f"{PREFIX}/documents/{document['id']}",
                json={"category": "x"},
                headers=_headers(subject, ORG_B) | {"If-Match": current.headers["etag"]},
            )
        ).status_code

    assert await edit("sub-dan+mfa", institutional) == 200  # administrator, institutional
    # An archivist is not entitled to `document.update` (matrix §5.3), even as the author.
    assert await edit("sub-cleo+mfa", institutional) == 403
    assert await edit("sub-dan+mfa", mine) == 403  # readable, not institutional
    assert await edit("sub-ada", mine) == 403  # readable (org), not the author
    assert await edit("sub-ben", mine) == 200


async def test_a_sealed_document_only_changes_its_visibility(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    document = (await _create(client)).json()
    await seal_document_as_owner(
        kimoko_postgres_at_head, ORG_B, UUID(document["id"]), people["sub-ben"]
    )
    url = f"{PREFIX}/documents/{document['id']}"
    etag = (await _get(client, document["id"], "sub-ben")).headers["etag"]
    base = _headers("sub-ben", ORG_B)
    refused = await client.patch(url, json={"title": "Non"}, headers=base | {"If-Match": etag})
    assert (refused.status_code, refused.json()["code"]) == (409, "DOCUMENT_SEALED")
    allowed = await client.patch(
        url, json={"internal_visibility": "restricted"}, headers=base | {"If-Match": etag}
    )
    assert allowed.status_code == 200
    assert allowed.json()["internal_visibility"] == "restricted"


async def test_a_continuation_must_be_readable_by_its_author(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    others = (await _create(client, "sub-ada", title="Fonds d'Ada")).json()  # in construction
    mine = (await _create(client, title="Tome 1")).json()
    refused = await _create(client, title="Tome 2", continues_document_id=others["id"])
    assert (refused.status_code, refused.json()["code"]) == (422, "VALIDATION_ERROR")
    foreign = (await _create(client, "sub-fay", ORG_C, title="Autre org")).json()
    assert (await _create(client, continues_document_id=foreign["id"])).status_code == 422
    ok = await _create(client, title="Tome 2", continues_document_id=mine["id"])
    assert ok.status_code == 201
    assert ok.json()["continues_document_id"] == mine["id"]


# --- List ----------------------------------------------------------------------------------------


async def test_the_list_pages_by_cursor_filters_and_sorts(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    for title in ("Charlie", "Alpha", "Bravo"):
        assert (await _create(client, title=title)).status_code == 201
    first = (await _list(client, "sub-ben", mine="true", sort="title", limit="2")).json()
    assert [d["title"] for d in first["items"]] == ["Alpha", "Bravo"]
    rest = (
        await _list(
            client, "sub-ben", mine="true", sort="title", limit="2", cursor=first["next_cursor"]
        )
    ).json()
    assert [d["title"] for d in rest["items"]] == ["Charlie"]
    assert rest["next_cursor"] is None
    newest = (await _list(client, "sub-ben", sort="updated")).json()["items"]
    assert [d["title"] for d in newest] == ["Bravo", "Alpha", "Charlie"]
    only_b = (await _list(client, "sub-ben", q="ravo")).json()["items"]
    assert [d["title"] for d in only_b] == ["Bravo"]
    assert (await _list(client, "sub-ben", q="%")).json()["items"] == []  # no wildcard injection
    assert (await _list(client, "sub-ben", state="sealed")).json()["items"] == []
    bad_sort = await _list(client, "sub-ben", sort="author")
    assert bad_sort.status_code == 422
    # A cursor belongs to its query (sort, filters, user).
    reused = await _list(
        client, "sub-ben", mine="true", sort="updated", cursor=first["next_cursor"]
    )
    assert (reused.status_code, reused.json()["code"]) == (400, "INVALID_CURSOR")


# --- Journal -------------------------------------------------------------------------------------


async def test_creation_and_update_are_journaled_without_content(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    created = await _create(client)
    await client.patch(
        f"{PREFIX}/documents/{created.json()['id']}",
        json={"description": CANARY},
        headers=_headers("sub-ben", ORG_B) | {"If-Match": created.headers["etag"]},
    )
    conn = await owner_connection(kimoko_postgres_at_head)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            rows = await conn.fetch(
                "SELECT operation, details::text AS d FROM app.audit_log"
                " WHERE operation LIKE 'DOCUMENT%' ORDER BY seq"
            )
    finally:
        await conn.close()
    assert [r["operation"] for r in rows] == ["DOCUMENT_CREATED", "DOCUMENT_UPDATED"]
    assert all(CANARY not in r["d"] for r in rows)
    assert "description" in rows[1]["d"]  # the field name, not its value
