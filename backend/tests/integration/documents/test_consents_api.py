"""Consents through the real private application (E4.5c; H-11, DB-13, R1, API-03, INV-1, INV-5,
INV-11, ADR 0026).

Canary: the name of a subject is nowhere in clear (database, journal, outbox, replays, page) and is
given by `GET /consents` to who manages the consents of that page only.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_blocks_api import _call, _draft, _file, _journal, _text
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _mark_archived, _page
from tests.integration.identity.test_me_api import ORG_B, ORG_C

pytestmark = pytest.mark.docker

CANARY = "canari-e45-personne"


def _consent(**more: object) -> dict[str, Any]:
    return {
        "subject_kind": "person",
        "subject_label": CANARY,
        "consent_type": "image_rights",
        "scope": "archive_and_publish",
    } | more


async def _record(
    client: httpx.AsyncClient, subject: str = "sub-ben", org: UUID = ORG_B, **body: object
) -> httpx.Response:
    return await _call(
        client,
        "POST",
        "/consents",
        subject=subject,
        org=org,
        body=_consent(**body),
        key=str(new_id()),
    )


async def _count(pg: KimokoPostgres, sql: str) -> int:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            return int(await conn.fetchval(sql))
    finally:
        await conn.close()


async def test_the_name_is_kept_encrypted_and_given_to_who_manages(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    pg = kimoko_postgres_at_head
    _, page, etag = await _draft(client, _text("Portrait"))
    block_id = page["blocks"][0]["id"]

    recorded = await _record(client, block_id=block_id)
    assert recorded.status_code == 201, recorded.text
    assert recorded.json()["page_id"] == page["id"]
    assert recorded.json()["valid"] is True
    assert CANARY not in recorded.text
    assert (await _record(client, page_id=page["id"], expires_at="2000-01-01")).json()[
        "valid"
    ] is False

    read = await _page(client, page["id"])
    assert read.headers["ETag"] != etag
    assert CANARY not in read.text
    assert [c["id"] for c in read.json()["blocks"][0]["consents"]] == [recorded.json()["id"]]
    assert len(read.json()["consents"]) == 1

    listed = await _call(client, "GET", f"/consents?page_id={page['id']}")
    assert [i["subject_label"] for i in listed.json()["items"]] == [CANARY, CANARY]
    of_block = await _call(client, "GET", f"/consents?block_id={block_id}")
    assert len(of_block.json()["items"]) == 1

    for table in ("consent", "audit_log", "outbox_event", "idempotency_key"):
        sql = f"SELECT count(*) FROM app.{table} t WHERE t::text LIKE '%{CANARY}%'"  # noqa: S608
        assert await _count(pg, sql) == 0, table
    assert (
        await _count(
            pg,
            "SELECT count(*) FROM app.consent WHERE position(convert_to("  # noqa: S608
            f"'{CANARY}', 'UTF8') IN subject_label_enc) > 0",
        )
        == 0
    )
    assert len(await _journal(pg, "CONSENT_RECORDED")) == 2


async def test_a_community_consent_needs_its_proof(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    pg = kimoko_postgres_at_head
    _, page, _ = await _draft(client, _text("Chant"))
    community = {"page_id": page["id"], "consent_type": "community_fpic"}

    missing = await _record(client, subject_kind="community", **community)
    assert missing.json()["code"] == "CONSENT_PROOF_REQUIRED"
    proof = await _file(pg, people["sub-ben"], "application/pdf", role="consent_proof")
    person = await _record(client, proof_file_id=proof, **community)
    assert person.status_code == 422

    for file_id in (
        await _file(pg, people["sub-ben"], "application/pdf"),  # a block file
        await _file(pg, people["sub-ada"], "application/pdf", role="consent_proof"),
        str(new_id()),
    ):
        refused = await _record(
            client, subject_kind="community", proof_file_id=file_id, **community
        )
        assert refused.json()["errors"][0]["code"] == "UNKNOWN_FILE", refused.text
    dirty = await _file(
        pg, people["sub-ben"], "application/pdf", role="consent_proof", state="pending"
    )
    refused = await _record(client, subject_kind="community", proof_file_id=dirty, **community)
    assert refused.json()["code"] == "FILE_NOT_CLEAN"

    accepted = await _record(client, subject_kind="community", proof_file_id=proof, **community)
    assert accepted.status_code == 201, accepted.text


async def test_others_see_neither_the_consents_nor_the_names(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    document_id, page, _ = await _draft(client, _text("Portrait"))
    consent_id = (await _record(client, page_id=page["id"])).json()["id"]

    outsiders = (
        ("sub-ada", ORG_B),
        ("sub-cleo+mfa", ORG_B),
        ("sub-dan+mfa", ORG_B),
        ("sub-fay", ORG_C),
    )
    for subject, org in outsiders:
        listed = await _call(
            client, "GET", f"/consents?page_id={page['id']}", subject=subject, org=org
        )
        assert listed.status_code == 404, subject
        assert CANARY not in listed.text
        recorded = await _record(client, subject, org, page_id=page["id"])
        assert recorded.status_code == 404, subject
        revoked = await _call(
            client, "POST", f"/consents/{consent_id}/revoke", subject=subject, org=org
        )
        assert revoked.status_code == 404, subject

    # Archived: another author reads the page, not its consents' names; the archivist does.
    await _mark_archived(kimoko_postgres_at_head, document_id, page["id"], people["sub-ben"])
    read = await _page(client, page["id"], "sub-ada")
    assert read.status_code == 200
    assert CANARY not in read.text
    listed = await _call(client, "GET", f"/consents?page_id={page['id']}", subject="sub-ada")
    assert listed.status_code == 403
    assert CANARY not in listed.text
    archivist = await _call(
        client, "GET", f"/consents?page_id={page['id']}", subject="sub-cleo+mfa"
    )
    assert archivist.json()["items"][0]["subject_label"] == CANARY


async def test_a_consent_is_revoked_once_and_announces_it(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    pg = kimoko_postgres_at_head
    document_id, page, _ = await _draft(client, _text("Portrait"))
    await _mark_archived(pg, document_id, page["id"], people["sub-ben"])
    # Recorded after archiving: it allows a later publication, the page does not change.
    before = (await _page(client, page["id"])).headers["ETag"]
    consent_id = (await _record(client, page_id=page["id"])).json()["id"]

    revoked = await _call(client, "POST", f"/consents/{consent_id}/revoke")
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["valid"] is False
    again = await _call(client, "POST", f"/consents/{consent_id}/revoke")
    assert again.json()["code"] == "CONSENT_ALREADY_REVOKED"
    assert (await _page(client, page["id"])).headers["ETag"] == before
    events = "SELECT count(*) FROM app.outbox_event WHERE event_type = 'ConsentRevoked'"
    assert await _count(pg, events) == 1
    assert len(await _journal(pg, "CONSENT_REVOKED")) == 1

    # INV-1: nothing of an archived page is ever deleted.
    with pytest.raises(Exception, match="consent_immutable"):
        await _owner_sql(pg, ORG_B, "DELETE FROM app.consent WHERE id = $1", UUID(consent_id))


async def test_deleting_a_draft_takes_its_consents_along(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    """ADR 0026: a block, then the page; the journal keeps their trace."""
    pg = kimoko_postgres_at_head
    _, page, _ = await _draft(client, _text("Un"), _text("Deux"))
    first, second = (b["id"] for b in page["blocks"])
    on_block = (await _record(client, block_id=first)).json()["id"]
    assert (await _record(client, block_id=second)).status_code == 201
    assert (await _record(client, page_id=page["id"])).status_code == 201

    etag = (await _page(client, page["id"])).headers["ETag"]
    removed = await _call(client, "DELETE", f"/blocks/{first}", etag)
    assert removed.status_code == 204, removed.text
    assert await _count(pg, "SELECT count(*) FROM app.consent") == 2
    gone = await _call(client, "POST", f"/consents/{on_block}/revoke")
    assert gone.status_code == 404

    deleted = await _call(client, "DELETE", f"/pages/{page['id']}", removed.headers["ETag"])
    assert deleted.status_code == 204, deleted.text
    assert await _count(pg, "SELECT count(*) FROM app.consent") == 0
    assert len(await _journal(pg, "CONSENT_DELETED_DRAFT")) == 3
