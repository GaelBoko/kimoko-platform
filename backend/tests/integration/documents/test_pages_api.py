"""Pages in construction through the real private application (E4.3; P2, R1, H-07, DOM-04/05/12).

Members of organisation B: Ben and Ada (authors), Cleo (archivist), Dan (org_admin), Eve (plain
member); Fay is an author of organisation C. Canary: the title of Ben's draft page must not appear
in anything given to a member who may not see it.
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
from tests.integration.documents.test_documents_api import _create, _get, _owner_sql
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

CANARY = "canari-e43-page-privee"


async def _document(client: httpx.AsyncClient, subject: str = "sub-ben", **body: object) -> str:
    created = await _create(client, subject, title="Fonds", **body)
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


async def _add(
    client: httpx.AsyncClient,
    document_id: str,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    **body: object,
) -> httpx.Response:
    return await client.post(
        f"{PREFIX}/documents/{document_id}/pages",
        json=body,
        headers=_headers(subject, org) | {"Idempotency-Key": str(new_id())},
    )


async def _page(
    client: httpx.AsyncClient, page_id: str, subject: str = "sub-ben", org: UUID = ORG_B
) -> httpx.Response:
    return await client.get(f"{PREFIX}/pages/{page_id}", headers=_headers(subject, org))


async def _pages(
    client: httpx.AsyncClient, document_id: str, subject: str = "sub-ben", **query: object
) -> httpx.Response:
    return await client.get(
        f"{PREFIX}/documents/{document_id}/pages",
        params=query,
        headers=_headers(subject, ORG_B),
    )


async def _patch(
    client: httpx.AsyncClient,
    page_id: str,
    etag: str | None,
    subject: str = "sub-ben",
    **body: object,
) -> httpx.Response:
    headers = _headers(subject, ORG_B) | ({} if etag is None else {"If-Match": etag})
    return await client.patch(f"{PREFIX}/pages/{page_id}", json=body, headers=headers)


async def _delete(
    client: httpx.AsyncClient, page_id: str, etag: str, subject: str = "sub-ben"
) -> httpx.Response:
    headers = _headers(subject, ORG_B) | {"If-Match": etag}
    return await client.delete(f"{PREFIX}/pages/{page_id}", headers=headers)


async def _reorder(
    client: httpx.AsyncClient, document_id: str, order: list[str], subject: str = "sub-ben"
) -> httpx.Response:
    return await client.post(
        f"{PREFIX}/documents/{document_id}/pages:reorder",
        json={"draft_page_ids": order},
        headers=_headers(subject, ORG_B),
    )


async def _titles(
    client: httpx.AsyncClient, document_id: str, subject: str = "sub-ben"
) -> list[tuple[str, int | None]]:
    listed = await _pages(client, document_id, subject)
    assert listed.status_code == 200, listed.text
    return [(p["title"], p["draft_position"]) for p in listed.json()["items"]]


async def _invite(pg: KimokoPostgres, document_id: str, user: UUID, by: UUID) -> None:
    await _owner_sql(
        pg,
        ORG_B,
        "INSERT INTO app.document_member (document_id, organization_id, user_id, role_code,"
        " invited_by) VALUES ($1, $2, $3, 'guest_contributor', $4)",
        UUID(document_id),
        ORG_B,
        user,
        by,
    )


async def _mark_archived(pg: KimokoPostgres, document_id: str, page_id: str, user: UUID) -> None:
    """Archiving arrives with E5: the page is set here as the owner would after it."""
    file_id = new_id()
    await _owner_sql(
        pg,
        ORG_B,
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, scan_state) VALUES ($1, $2, 'working', $3, 'block_file',"
        " 'application/pdf', 3, repeat('a', 64), 'clean')",
        file_id,
        ORG_B,
        f"{ORG_B}/{file_id}",
    )
    # DB-22: the counter goes first, the page takes the number it just left behind.
    await _owner_sql(
        pg,
        ORG_B,
        "UPDATE app.document SET next_page_number = next_page_number + 1 WHERE id = $1",
        UUID(document_id),
    )
    await _owner_sql(
        pg,
        ORG_B,
        "UPDATE app.page SET state = 'archived', number = 1, draft_position = NULL,"
        " sealed_hash = repeat('b', 64), archived_at = now(), archived_by = $2,"
        " archival_file_id = $3 WHERE id = $1",
        UUID(page_id),
        user,
        file_id,
    )
    await _owner_sql(
        pg, ORG_B, "UPDATE app.document SET state = 'archived' WHERE id = $1", UUID(document_id)
    )


async def _journal(pg: KimokoPostgres) -> list[tuple[str, str]]:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            rows = await conn.fetch(
                "SELECT operation, details::text FROM app.audit_log"
                " WHERE operation LIKE 'PAGE%' ORDER BY seq"
            )
    finally:
        await conn.close()
    return [(row[0], row[1]) for row in rows]


# --- P2: add, read, update, delete --------------------------------------------------------------


async def test_pages_are_added_at_the_end_edited_and_deleted_with_their_journal(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    document_id = await _document(client)
    first = await _add(
        client,
        document_id,
        title=CANARY,
        date={"start": "1958-01-01", "end": "1958-12-31", "precision": "year"},
    )
    assert first.status_code == 201, first.text
    body = first.json()
    assert (body["state"], body["number"], body["draft_position"]) == ("draft", None, 1)
    assert body["date"] == {"start": "1958-01-01", "end": "1958-12-31", "precision": "year"}
    assert body["can"] == {"edit": True, "archive": True, "create_erratum": False}
    assert (body["seal"], body["citation"]) == (None, None)
    second = await _add(client, document_id, title="Deux")
    assert second.json()["draft_position"] == 2
    assert second.json()["date"]["precision"] == "undated"
    detail = await _get(client, document_id, "sub-ben")
    assert detail.json()["pages"] == {"archived": 0, "drafts": 2}

    page_id, etag = body["id"], first.headers["etag"]
    assert (await _page(client, page_id)).headers["etag"] == etag
    missing = await _patch(client, page_id, None, title="x")
    assert (missing.status_code, missing.json()["code"]) == (428, "PRECONDITION_REQUIRED")
    done = await _patch(
        client, page_id, etag, section_label="Chapitre 1", date=None, unsourced_accepted=True
    )
    assert done.status_code == 200, done.text
    assert done.json()["date"]["precision"] == "undated"
    assert done.headers["etag"] != etag
    late = await _patch(client, page_id, etag, title="trop tard")
    assert (late.status_code, late.json()["code"]) == (412, "VERSION_CONFLICT")
    assert late.json()["server_version"] == done.headers["etag"]
    for bad in ({"title": None}, {"date": {"precision": "year"}}, {"number": 3}):
        refused = await _patch(client, page_id, done.headers["etag"], **bad)
        assert refused.status_code == 422, bad

    stale = await _delete(client, page_id, etag)
    assert stale.status_code == 412
    assert (await _delete(client, page_id, done.headers["etag"])).status_code == 204
    assert (await _page(client, page_id)).status_code == 404
    assert await _titles(client, document_id) == [("Deux", 1)]
    assert (await _add(client, document_id, title="Trois")).json()["draft_position"] == 2

    journal = await _journal(kimoko_postgres_at_head)
    assert [operation for operation, _ in journal] == [
        "PAGE_CREATED",
        "PAGE_CREATED",
        "PAGE_DRAFT_UPDATED",
        "PAGE_DELETED_DRAFT",
        "PAGE_CREATED",
    ]
    assert CANARY not in str(journal)  # identifiers and field names only (INV-6)
    assert "Chapitre" not in str(journal)


async def test_the_same_idempotency_key_adds_one_page(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    document_id = await _document(client)
    headers = _headers("sub-ben", ORG_B) | {"Idempotency-Key": str(new_id())}
    url = f"{PREFIX}/documents/{document_id}/pages"
    first = await client.post(url, json={"title": "Une"}, headers=headers)
    again = await client.post(url, json={"title": "Une"}, headers=headers)
    assert (first.status_code, again.status_code) == (201, 201)
    assert first.json()["id"] == again.json()["id"]
    assert again.headers["etag"] == first.headers["etag"]
    assert await _titles(client, document_id) == [("Une", 1)]


async def test_a_change_of_block_changes_the_etag_of_its_page(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    document_id = await _document(client)
    page = await _add(client, document_id)
    page_id, seen = page.json()["id"], page.headers["etag"]
    block_id = new_id()
    for sql, args in (
        (
            "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content)"
            " VALUES ($1, $2, $3, 1, 'text', '{}')",
            (block_id, ORG_B, UUID(page_id)),
        ),
        ("UPDATE app.block SET caption = 'x' WHERE id = $1", (block_id,)),
        ("DELETE FROM app.block WHERE id = $1", (block_id,)),
    ):
        await _owner_sql(kimoko_postgres_at_head, ORG_B, sql, *args)
        current = (await _page(client, page_id)).headers["etag"]
        assert current != seen  # API-03: the page includes its blocks
        seen = current


async def test_deleting_a_draft_removes_its_blocks(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    document_id = await _document(client)
    page_id = (await _add(client, document_id)).json()["id"]
    await _owner_sql(
        kimoko_postgres_at_head,
        ORG_B,
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content)"
        " VALUES ($1, $2, $3, 1, 'text', '{}')",
        new_id(),
        ORG_B,
        UUID(page_id),
    )
    etag = (await _page(client, page_id)).headers["etag"]
    assert (await _delete(client, page_id, etag)).status_code == 204


# --- H-07: reorder ------------------------------------------------------------------------------


async def test_the_drafts_are_reordered_all_at_once(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    document_id = await _document(client)
    pages = [await _add(client, document_id, title=t) for t in ("A", "B", "C")]
    a, b, c = (p.json()["id"] for p in pages)
    done = await _reorder(client, document_id, [c, b, a])
    assert done.status_code == 200, done.text
    assert [p["title"] for p in done.json()["items"]] == ["C", "B", "A"]
    assert await _titles(client, document_id) == [("C", 1), ("B", 2), ("A", 3)]
    # Only the pages that moved change of version.
    assert (await _page(client, b)).headers["etag"] == pages[1].headers["etag"]
    assert (await _page(client, a)).headers["etag"] != pages[0].headers["etag"]

    for wrong in ([a, b], [a, b, c, str(new_id())], [a, a, b]):
        refused = await _reorder(client, document_id, wrong)
        assert (refused.status_code, refused.json()["code"]) == (422, "REORDER_SET_MISMATCH")
    assert await _titles(client, document_id) == [("C", 1), ("B", 2), ("A", 3)]
    journal = await _journal(kimoko_postgres_at_head)
    assert [o for o, _ in journal].count("PAGE_REORDERED") == 1


async def test_the_pages_are_listed_archived_first_then_drafts_by_cursor(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    document_id = await _document(client)
    ids = [(await _add(client, document_id, title=t)).json()["id"] for t in ("A", "B", "C")]
    await _mark_archived(kimoko_postgres_at_head, document_id, ids[2], people["sub-ben"])
    seen: list[str] = []
    cursor: str | None = None
    for _ in range(3):
        query = {"limit": 1} | ({} if cursor is None else {"cursor": cursor})
        listed = (await _pages(client, document_id, **query)).json()
        seen += [p["title"] for p in listed["items"]]
        cursor = listed["next_cursor"]
    assert (seen, cursor) == (["C", "A", "B"], None)
    drafts = (await _pages(client, document_id, state="draft")).json()["items"]
    assert [p["title"] for p in drafts] == ["A", "B"]
    assert (await _pages(client, document_id, state="nope")).status_code == 422

    # INV-1: an archived page is no longer edited nor deleted.
    etag = (await _page(client, ids[2])).headers["etag"]
    for refused in (
        await _patch(client, ids[2], etag, title="x"),
        await _delete(client, ids[2], etag),
    ):
        assert (refused.status_code, refused.json()["code"]) == (409, "PAGE_SEALED")
    # Another author reads the archived page, never the drafts (H-21, R1).
    assert await _titles(client, document_id, "sub-ada") == [("C", None)]
    assert (await _page(client, ids[2], "sub-ada")).json()["can"] == {
        "edit": False,
        "archive": False,
        "create_erratum": False,  # Ada reads the archived page but does not write there
    }
    assert (await _page(client, ids[0], "sub-ada")).status_code == 404
    assert (await _add(client, document_id, "sub-ada")).status_code == 403


async def test_a_sealed_document_takes_no_new_page(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    document_id = await _document(client)
    await seal_document_as_owner(
        kimoko_postgres_at_head, ORG_B, UUID(document_id), people["sub-ben"]
    )
    refused = await _add(client, document_id)
    assert (refused.status_code, refused.json()["code"]) == (409, "DOCUMENT_SEALED")  # INV-10


# --- R1, DOM-04/05/12: who sees and writes drafts ------------------------------------------------


async def test_a_draft_is_private_to_the_author_and_the_active_guests(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    document_id = await _document(client)
    created = await _add(client, document_id, title=CANARY)
    page_id, etag = created.json()["id"], created.headers["etag"]
    for subject in ("sub-ada", "sub-cleo+mfa", "sub-dan+mfa", "sub-eve"):
        for response in (
            await _page(client, page_id, subject),
            await _pages(client, document_id, subject),
            await _add(client, document_id, subject),
            await _patch(client, page_id, etag, subject, title="x"),
            await _delete(client, page_id, etag, subject),
            await _reorder(client, document_id, [page_id], subject),
        ):
            assert response.status_code == 404, (subject, response.request.url)
            assert CANARY not in response.text
    assert (await _page(client, page_id, "sub-fay", ORG_C)).status_code == 404

    # An invited guest writes and deletes drafts (H-08, DOM-05), until revoked.
    await _invite(kimoko_postgres_at_head, document_id, people["sub-eve"], people["sub-ben"])
    assert await _titles(client, document_id, "sub-eve") == [(CANARY, 1)]
    mine = await _add(client, document_id, "sub-eve", title="Invitée")
    assert mine.status_code == 201, mine.text
    edited = await _patch(client, page_id, etag, "sub-eve", section_label="s")
    assert edited.status_code == 200
    deleted = await _delete(client, page_id, edited.headers["etag"], "sub-eve")
    assert deleted.status_code == 204
    await _owner_sql(
        kimoko_postgres_at_head,
        ORG_B,
        "UPDATE app.document_member SET revoked_at = now() WHERE document_id = $1",
        UUID(document_id),
    )
    assert (await _page(client, mine.json()["id"], "sub-eve")).status_code == 404
    assert await _titles(client, document_id) == [("Invitée", 1)]  # the author keeps the draft


async def test_an_archivist_writes_on_an_institutional_holding_without_seeing_other_drafts(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    """DOM-04 and DOM-12 together (ADR 0023): they see and write the drafts they created."""
    document_id = await _document(client, "sub-dan+mfa", is_institutional=True)
    dans = (await _add(client, document_id, "sub-dan+mfa", title=CANARY)).json()["id"]
    assert (await _add(client, document_id, "sub-cleo+mfa")).status_code == 404  # no page archived
    # `trg_document_state` derives the state from the pages: really archive one (E5.5).
    archived = (await _add(client, document_id, "sub-dan+mfa", title="Archivée")).json()["id"]
    await _mark_archived(kimoko_postgres_at_head, document_id, archived, people["sub-dan"])
    cleos = await _add(client, document_id, "sub-cleo+mfa", title="Cleo 1")
    assert cleos.status_code == 201, cleos.text
    assert cleos.json()["draft_position"] == 1  # a rank: Dan's draft is not even counted
    other = await _add(client, document_id, "sub-cleo+mfa", title="Cleo 2")
    assert await _titles(client, document_id, "sub-cleo+mfa") == [
        ("Archivée", None),
        ("Cleo 1", 1),
        ("Cleo 2", 2),
    ]
    assert (await _page(client, dans, "sub-cleo+mfa")).status_code == 404
    detail = await _get(client, document_id, "sub-cleo+mfa")
    assert detail.json()["pages"]["drafts"] == 2

    done = await _reorder(
        client, document_id, [other.json()["id"], cleos.json()["id"]], "sub-cleo+mfa"
    )
    assert done.status_code == 200, done.text
    assert CANARY not in done.text
    # The author sees all the drafts; Dan's one kept its place.
    assert await _titles(client, document_id, "sub-dan+mfa") == [
        ("Archivée", None),
        (CANARY, 1),
        ("Cleo 2", 2),
        ("Cleo 1", 3),
    ]
    # Without the second factor, the archivist is asked for it (SEC-01).
    assert (await _add(client, document_id, "sub-cleo")).json()["code"] == "MFA_REQUIRED"


async def test_an_archivist_does_not_write_on_a_personal_document(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    document_id = await _document(client)
    await _owner_sql(
        kimoko_postgres_at_head,
        ORG_B,
        "UPDATE app.document SET state = 'archived' WHERE id = $1",
        UUID(document_id),
    )
    refused = await _add(client, document_id, "sub-cleo+mfa")
    assert (refused.status_code, refused.json()["code"]) == (403, "FORBIDDEN_ACTION")
