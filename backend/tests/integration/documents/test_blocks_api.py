"""Blocks through the real private application (E4.4; P2, SEC-11, R1, API-03, INV-1, INV-11).

Ben and Ada are authors of organisation B, Fay of organisation C. Canary: the text of a block of
Ben's draft must not appear in anything given to a member who may not see it.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from kimoko.modules.storage.api import encrypted_size
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import (
    _add,
    _document,
    _invite,
    _mark_archived,
    _page,
)
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

CANARY = "canari-e44-bloc-prive"


def _rich(value: str) -> dict[str, Any]:
    paragraph = {"type": "paragraph", "content": [{"type": "text", "text": value}]}
    return {"type": "doc", "content": [paragraph]}


def _text(value: str, **more: object) -> dict[str, Any]:
    return {"type": "text", "text_content": _rich(value)} | more


async def _file(
    pg: KimokoPostgres,
    user: UUID,
    media_type: str = "image/png",
    *,
    state: str = "clean",
    role: str = "block_file",
) -> str:
    """A file as ingestion leaves it: the record and the upload of its creator."""
    file_id = new_id()
    sha256 = file_id.hex * 2
    await _owner_sql(
        pg,
        ORG_B,
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, encryption, scan_state, created_by) VALUES ($1, $2, 'working', $3,"
        " $4::text::app.file_role, $5, $6, $7, 'org_dek', $8::text::app.scan_state, $9)",
        file_id,
        ORG_B,
        f"{ORG_B}/{file_id}",
        role,
        media_type,
        encrypted_size(1000),
        sha256,
        state,
        user,
    )
    await _owner_sql(
        pg,
        ORG_B,
        "INSERT INTO app.upload (id, organization_id, purpose, filename, announced_media_type,"
        " announced_size, announced_sha256, s3_upload_id, working_key, part_size, file_id,"
        " scan_state, completed_at, expires_at, created_by) VALUES ($1, $2, $3, 'f', $4, 1000, $5,"
        " 's3', $6, 5242880, $7, $8::text::app.scan_state, now(), now(), $9)",
        new_id(),
        ORG_B,
        role,
        media_type,
        sha256,
        f"{ORG_B}/uploads/{file_id}",
        file_id,
        state,
        user,
    )
    return str(file_id)


async def _draft(
    client: httpx.AsyncClient, *blocks: dict[str, Any], **document: object
) -> tuple[str, dict[str, Any], str]:
    """(document id, page body, ETag of the page) of a draft of Ben."""
    document_id = await _document(client, **document)
    created = await _add(client, document_id, blocks=list(blocks))
    assert created.status_code == 201, created.text
    return document_id, created.json(), created.headers["ETag"]


async def _call(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    etag: str | None = None,
    *,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    body: object = None,
    key: str | None = None,
) -> httpx.Response:
    headers = _headers(subject, org)
    if etag is not None:
        headers["If-Match"] = etag
    if key is not None:
        headers["Idempotency-Key"] = key
    return await client.request(method, f"{PREFIX}{path}", json=body, headers=headers)


async def _journal(pg: KimokoPostgres, operation: str) -> list[dict[str, Any]]:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            rows = await conn.fetch(
                "SELECT details::text FROM app.audit_log WHERE operation = $1 ORDER BY seq",
                operation,
            )
    finally:
        await conn.close()
    return [json.loads(row[0]) for row in rows]


# --- Creation and reading -------------------------------------------------------------------


async def test_a_page_is_created_with_its_blocks(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    image = await _file(kimoko_postgres_at_head, people["sub-ben"])
    audio = await _file(kimoko_postgres_at_head, people["sub-ben"], "audio/ogg")
    pdf = await _file(kimoko_postgres_at_head, people["sub-ben"], "application/pdf")
    _, page, etag = await _draft(
        client,
        _text(CANARY),
        {"type": "image", "file_id": image, "caption": "Le marché", "language": "ln"},
        {"type": "audio", "file_id": audio, "sensitivity": "identifiable_person"},
        {"type": "pdf", "file_id": pdf},
        language="en",
    )

    read = await _page(client, page["id"])
    assert read.headers["ETag"] == etag
    assert read.json()["blocks"] == page["blocks"]
    first, second, third, fourth = page["blocks"]
    assert [b["position"] for b in page["blocks"]] == [1, 2, 3, 4]
    assert first["text_plain"] == CANARY
    assert first["text_content"] == _rich(CANARY)
    assert first["language"] == "en"  # the language of the document
    assert first["unsourced"] is True
    assert first["trust"] == {
        "status": "documented_fact",
        "origin": "human",
        "validation_level": "proposed",
        "validated_by": None,
        "validated_at": None,
    }
    assert second["file"] == {
        "id": image,
        "media_type": "image/png",
        "size_bytes": 1000,  # of the clear text, not of the encrypted object
        "sha256": UUID(image).hex * 2,
    }
    assert (second["caption"], second["language"]) == ("Le marché", "ln")
    assert third["sensitivity"] == "identifiable_person"
    assert fourth["type"] == "pdf"
    created = await _journal(kimoko_postgres_at_head, "PAGE_CREATED")
    assert created[-1]["blocks"] == 4
    assert CANARY not in json.dumps(created)


async def test_a_refused_block_leaves_no_page(client: httpx.AsyncClient, people: dict[str, UUID]):
    document_id = await _document(client)
    refused = await _add(client, document_id, blocks=[_text("a"), {"type": "image"}])
    assert refused.status_code == 422, refused.text
    listed = await _call(client, "GET", f"/documents/{document_id}/pages")
    assert listed.json()["items"] == []


@pytest.mark.parametrize(
    "block",
    [
        {"type": "text"},
        {"type": "video", "file_id": str(UUID(int=1))},
        _text("a", text_plain="forgé"),
        _text("a", status="documented_fact"),
        _text("a", sacred_archive_requested=True),
        _text("a", language="français"),
        _text("a", caption="x" * 2001),
        {"type": "text", "text_content": {"type": "doc", "content": [{"type": "iframe"}]}},
    ],
)
async def test_invalid_blocks_are_refused(
    client: httpx.AsyncClient, people: dict[str, UUID], block: dict[str, Any]
):
    _, page, etag = await _draft(client)
    refused = await _call(client, "POST", f"/pages/{page['id']}/blocks", etag, body=block)
    assert refused.status_code == 422, refused.text


async def test_oversized_and_too_deep_contents_are_refused(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    _, page, etag = await _draft(client)
    path = f"/pages/{page['id']}/blocks"
    too_big = await _call(client, "POST", path, etag, body=_text("x" * 1_100_000))
    assert (too_big.status_code, too_big.json()["code"]) == (413, "PAYLOAD_TOO_LARGE")
    node: dict[str, Any] = {"type": "paragraph"}
    for _ in range(80):
        node = {"type": "blockquote", "content": [node]}
    deep = {"type": "text", "text_content": {"type": "doc", "content": [node]}}
    refused = await _call(client, "POST", path, etag, body=deep)
    assert refused.status_code == 422
    assert refused.json()["errors"][0]["code"] == "TOO_DEEP"
    # Nesting that would exhaust the stack of the JSON parser is an error of the client too.
    raw = '{"type":"text","text_content":' + "[" * 100_000 + "]" * 100_000 + "}"
    headers = _headers("sub-ben", ORG_B) | {"If-Match": etag, "Content-Type": "application/json"}
    for extra in ({}, {"Idempotency-Key": str(new_id())}):
        bomb = await client.post(f"{PREFIX}{path}", content=raw, headers=headers | extra)
        assert bomb.status_code in (400, 422), bomb.text


# --- Writing --------------------------------------------------------------------------------


async def test_blocks_are_added_edited_reordered_and_removed_under_the_page_etag(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    _, page, etag = await _draft(client, _text("un"))
    path = f"/pages/{page['id']}/blocks"

    assert (await _call(client, "POST", path, body=_text("deux"))).status_code == 428
    stale = await _call(client, "POST", path, '"autre"', body=_text("deux"))
    assert (stale.status_code, stale.json()["server_version"]) == (412, etag)

    key = str(new_id())
    added = await _call(client, "POST", path, etag, body=_text("deux"), key=key)
    assert added.status_code == 201, added.text
    assert added.headers["ETag"] != etag
    replayed = await _call(client, "POST", path, etag, body=_text("deux"), key=key)
    assert (replayed.json(), replayed.headers["ETag"]) == (added.json(), added.headers["ETag"])
    etag = added.headers["ETag"]
    third = await _call(client, "POST", path, etag, body=_text("trois"))
    etag = third.headers["ETag"]
    one, two, three = [b["id"] for b in (await _page(client, page["id"])).json()["blocks"]]

    patched = await _call(
        client,
        "PATCH",
        f"/blocks/{two}",
        etag,
        body={"text_content": _rich("DEUX"), "sensitivity": "sacred", "caption": "note"},
    )
    assert patched.status_code == 200, patched.text
    assert (patched.json()["text_plain"], patched.json()["sensitivity"]) == ("DEUX", "sacred")
    assert patched.headers["ETag"] != etag
    etag = patched.headers["ETag"]
    same = await _call(client, "PATCH", f"/blocks/{two}", etag, body={"caption": "note"})
    assert same.headers["ETag"] == etag  # nothing changed, nothing written
    for invalid in ({"language": None}, {"file_id": str(new_id())}, {"type": "image"}):
        refused = await _call(client, "PATCH", f"/blocks/{two}", etag, body=invalid)
        assert refused.status_code == 422, invalid

    removed = await _call(client, "DELETE", f"/blocks/{two}", etag)
    assert removed.status_code == 204
    etag = removed.headers["ETag"]
    assert [b["position"] for b in (await _page(client, page["id"])).json()["blocks"]] == [1, 2]

    mismatch = await _call(client, "POST", f"{path}:reorder", etag, body={"block_ids": [one]})
    assert (mismatch.status_code, mismatch.json()["code"]) == (422, "REORDER_SET_MISMATCH")
    order = await _call(client, "POST", f"{path}:reorder", etag, body={"block_ids": [three, one]})
    assert order.status_code == 200, order.text
    assert [b["text_plain"] for b in order.json()["items"]] == ["trois", "un"]
    assert order.headers["ETag"] != etag
    assert (await _page(client, page["id"])).headers["ETag"] == order.headers["ETag"]

    changes = await _journal(kimoko_postgres_at_head, "PAGE_DRAFT_UPDATED")
    assert [c["change"] for c in changes] == [
        "block_added",
        "block_added",
        "block_updated",
        "block_removed",
        "blocks_reordered",
    ]
    assert changes[2]["fields"] == ["caption", "sensitivity", "text_content"]
    assert "DEUX" not in json.dumps(changes)


# --- Files ----------------------------------------------------------------------------------


async def test_only_ones_own_clean_file_of_the_right_type_is_attached(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    pg = kimoko_postgres_at_head
    ben, ada = people["sub-ben"], people["sub-ada"]
    _, page, etag = await _draft(client)
    path = f"/pages/{page['id']}/blocks"

    async def attach(file_id: str, kind: str = "image") -> tuple[int, str]:
        body = {"type": kind, "file_id": file_id}
        response = await _call(client, "POST", path, etag, body=body)
        problem = response.json()
        errors = problem.get("errors") or [{}]
        return response.status_code, errors[0].get("code") or problem["code"]

    assert await attach(await _file(pg, ben, state="pending")) == (422, "FILE_NOT_CLEAN")
    assert await attach(await _file(pg, ben, state="infected")) == (422, "FILE_NOT_CLEAN")
    # Someone else's file, a consent proof and an unknown identifier look alike.
    for file_id in (
        await _file(pg, ada),
        await _file(pg, ben, role="consent_proof"),
        str(new_id()),
    ):
        assert await attach(file_id) == (422, "UNKNOWN_FILE")
    assert await attach(await _file(pg, ben), "pdf") == (422, "MEDIA_TYPE_MISMATCH")
    assert await attach(await _file(pg, ben), "audio") == (422, "MEDIA_TYPE_MISMATCH")
    assert (await _page(client, page["id"])).json()["blocks"] == []


# --- Rights ---------------------------------------------------------------------------------


async def test_a_private_draft_gives_nothing_to_others(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    pg = kimoko_postgres_at_head
    image = await _file(pg, people["sub-ben"])
    _, page, etag = await _draft(client, _text(CANARY), {"type": "image", "file_id": image})
    block = page["blocks"][0]["id"]
    calls: list[tuple[str, str, object]] = [
        ("GET", f"/pages/{page['id']}", None),
        ("POST", f"/pages/{page['id']}/blocks", _text("intrus")),
        ("PATCH", f"/blocks/{block}", {"caption": "intrus"}),
        ("DELETE", f"/blocks/{block}", None),
        ("POST", f"/pages/{page['id']}/blocks:reorder", {"block_ids": [block]}),
        ("GET", f"/pages/{page['id']}/files/{image}:download-url", None),
    ]
    for subject, org in (
        ("sub-ada", ORG_B),
        ("sub-cleo+mfa", ORG_B),
        ("sub-dan+mfa", ORG_B),
        ("sub-fay", ORG_C),
    ):
        for method, path, body in calls:
            response = await _call(client, method, path, etag, subject=subject, org=org, body=body)
            assert response.status_code == 404, (subject, method, path, response.text)
            assert CANARY not in response.text
    assert (await _page(client, page["id"])).headers["ETag"] == etag  # untouched


async def test_a_guest_adds_their_own_file(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    pg = kimoko_postgres_at_head
    document_id, page, etag = await _draft(client)
    await _invite(pg, document_id, people["sub-ada"], people["sub-ben"])
    image = await _file(pg, people["sub-ada"])
    added = await _call(
        client,
        "POST",
        f"/pages/{page['id']}/blocks",
        etag,
        subject="sub-ada",
        body={"type": "image", "file_id": image},
    )
    assert added.status_code == 201, added.text
    # The author keeps the guest's file while editing its block.
    block = added.json()["id"]
    kept = await _call(
        client,
        "PATCH",
        f"/blocks/{block}",
        added.headers["ETag"],
        body={"file_id": image, "caption": "vu"},
    )
    assert kept.status_code == 200, kept.text


# --- Archived page and download link --------------------------------------------------------


async def test_an_archived_page_is_read_but_its_blocks_no_longer_change(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    pg = kimoko_postgres_at_head
    image = await _file(pg, people["sub-ben"])
    other = await _file(pg, people["sub-ben"])
    document_id, page, _ = await _draft(client, {"type": "image", "file_id": image})
    block = page["blocks"][0]["id"]
    await _mark_archived(pg, document_id, page["id"], people["sub-ben"])
    read = await _page(client, page["id"], "sub-ada")
    assert [b["id"] for b in read.json()["blocks"]] == [block]
    etag = (await _page(client, page["id"])).headers["ETag"]

    for method, path, body in (
        ("POST", f"/pages/{page['id']}/blocks", _text("après")),
        ("PATCH", f"/blocks/{block}", {"caption": "après"}),
        ("DELETE", f"/blocks/{block}", None),
        ("POST", f"/pages/{page['id']}/blocks:reorder", {"block_ids": [block]}),
    ):
        refused = await _call(client, method, path, etag, body=body)
        assert (refused.status_code, refused.json()["code"]) == (409, "PAGE_SEALED"), path
    # Ada may read, not write.
    forbidden = await _call(
        client, "DELETE", f"/blocks/{block}", etag, subject="sub-ada", body=None
    )
    assert forbidden.status_code == 403

    link = await _call(
        client, "GET", f"/pages/{page['id']}/files/{image}:download-url", subject="sub-ada"
    )
    assert link.status_code == 200, link.text
    assert link.json()["url"].startswith(f"{PREFIX}/files/content/")
    accessed = await _journal(pg, "FILE_ACCESSED")
    assert accessed == [{"role": "block_file"}]
    # A file that is not on this page has no link here.
    absent = await _call(client, "GET", f"/pages/{page['id']}/files/{other}:download-url")
    assert absent.status_code == 404
