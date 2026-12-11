"""Guest contributors and internal visibility (E4.6; H-08, H-21, H-36, DOM-05, DOM-12, SEC-02,
INV-4, INV-5, INV-6).

Canary: the text of Ben's draft is given to a guest while invited, and to nobody else.
"""

from __future__ import annotations

from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_blocks_api import _call, _draft, _journal, _text
from tests.integration.documents.test_pages_api import _mark_archived, _page
from tests.integration.identity.test_me_api import ORG_B, ORG_C

pytestmark = pytest.mark.docker

CANARY = "canari-e46-brouillon"
ADMIN = "sub-dan+mfa"


async def _invite(
    client: httpx.AsyncClient,
    document_id: str,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    **body: object,
) -> httpx.Response:
    return await _call(
        client,
        "POST",
        f"/documents/{document_id}/members",
        subject=subject,
        org=org,
        body=body,
        key=str(new_id()),
    )


async def test_an_invited_member_writes_the_draft_until_revoked(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    document_id, page, _ = await _draft(client, _text(CANARY))
    assert (await _page(client, page["id"], "sub-eve")).status_code == 404

    invited = await _invite(client, document_id, user_id=str(people["sub-eve"]))
    assert invited.status_code == 201, invited.text
    assert invited.json()["invited_by"] == str(people["sub-ben"])
    assert "email" not in invited.json()
    read = await _page(client, page["id"], "sub-eve")
    assert CANARY in read.text
    # DOM-05: a guest deletes a draft of the document; they never manage the guests.
    forbidden = await _invite(client, document_id, "sub-eve", user_id=str(people["sub-ada"]))
    assert forbidden.status_code == 403
    listed = await _call(client, "GET", f"/documents/{document_id}/members")
    assert [i["user_id"] for i in listed.json()["items"]] == [str(people["sub-eve"])]

    path = f"/documents/{document_id}/members/{people['sub-eve']}"
    assert (await _call(client, "DELETE", path)).status_code == 204
    assert (await _page(client, page["id"], "sub-eve")).status_code == 404
    assert (await _call(client, "DELETE", path)).status_code == 404

    again = await _invite(client, document_id, user_id=str(people["sub-eve"]))
    assert again.status_code == 201, again.text
    etag = (await _page(client, page["id"], "sub-eve")).headers["ETag"]
    deleted = await _call(client, "DELETE", f"/pages/{page['id']}", etag, subject="sub-eve")
    assert deleted.status_code == 204, deleted.text
    assert len(await _journal(kimoko_postgres_at_head, "GUEST_INVITED")) == 2
    assert await _journal(kimoko_postgres_at_head, "GUEST_REVOKED") == [
        {"user_id": str(people["sub-eve"])}
    ]


async def test_only_an_active_member_is_invited(client: httpx.AsyncClient, people: dict[str, UUID]):
    document_id, _, _ = await _draft(client, _text("Récit"))
    for body, code in (
        ({"user_id": str(people["sub-fay"])}, "UNKNOWN_MEMBER"),  # another organisation
        ({"user_id": str(new_id())}, "UNKNOWN_MEMBER"),
        ({"email": "personne@example.org"}, "UNKNOWN_MEMBER"),
        ({"user_id": str(people["sub-ben"])}, "CANNOT_INVITE"),
    ):
        refused = await _invite(client, document_id, **body)
        assert refused.json()["errors"][0]["code"] == code, refused.text
    assert (await _invite(client, document_id)).status_code == 422
    assert (await _invite(client, document_id, user_id=str(people["sub-eve"]))).status_code == 201
    twice = await _invite(client, document_id, user_id=str(people["sub-eve"]))
    assert twice.json()["errors"][0]["code"] == "ALREADY_INVITED"


async def test_a_document_in_construction_is_managed_by_its_author_only(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    document_id, _, _ = await _draft(client, _text("Récit"))
    for subject, org in (("sub-ada", ORG_B), (ADMIN, ORG_B), ("sub-fay", ORG_C)):
        refused = await _invite(client, document_id, subject, org, user_id=str(people["sub-eve"]))
        assert refused.status_code == 404, subject
        listed = await _call(
            client, "GET", f"/documents/{document_id}/members", subject=subject, org=org
        )
        assert listed.status_code == 404, subject


async def test_restricted_visibility_and_the_administrator(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    """H-21, SEC-02: once archived, `restricted` stays with the author, guests, archivists and
    administrators. An administrator manages the guests but never invites themself (DOM-12)."""
    document_id, page, _ = await _draft(client, _text("Récit"), internal_visibility="restricted")
    await _mark_archived(kimoko_postgres_at_head, document_id, page["id"], people["sub-ben"])

    assert (await _page(client, page["id"], "sub-ada")).status_code == 404
    for subject in ("sub-cleo+mfa", ADMIN):
        assert (await _page(client, page["id"], subject)).status_code == 200, subject
    archivist = await _invite(client, document_id, "sub-cleo+mfa", user_id=str(people["sub-ada"]))
    assert archivist.status_code == 403
    itself = await _invite(client, document_id, ADMIN, user_id=str(people["sub-dan"]))
    assert itself.json()["errors"][0]["code"] == "CANNOT_INVITE"
    invited = await _invite(client, document_id, ADMIN, user_id=str(people["sub-ada"]))
    assert invited.status_code == 201, invited.text
    assert (await _page(client, page["id"], "sub-ada")).status_code == 200
    guest = await _call(client, "GET", f"/documents/{document_id}", subject="sub-ada")
    assert guest.json()["can"]["archive_pages"] is False  # H-08

    detail = await _call(client, "GET", f"/documents/{document_id}")
    assert detail.json()["can"]["invite"] is True
    opened = await _call(
        client,
        "PATCH",
        f"/documents/{document_id}",
        detail.headers["ETag"],
        body={"internal_visibility": "org"},
    )
    assert opened.status_code == 200, opened.text
    revoked = await _call(client, "DELETE", f"/documents/{document_id}/members/{people['sub-ada']}")
    assert revoked.status_code == 204
    assert (await _page(client, page["id"], "sub-ada")).status_code == 200  # `org` now
