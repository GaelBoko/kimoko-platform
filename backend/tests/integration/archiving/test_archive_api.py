"""`POST /pages/{id}/archive` through the real private application and a real MinIO (E5.4c;
R5, INV-1, INV-2, INV-6, INV-11, ADR 0031, 0033). The renderer and the validator are doubles.

Canary: the title of Ben's page must reach neither the journal nor the outbox, nor the response.
"""

from __future__ import annotations

import base64
import json
from datetime import timedelta
from uuid import UUID

import pytest

from kimoko.core.security.action_tokens import ActionPurpose
from kimoko.main_api import PREFIX
from tests.fixtures.archive_api import TITLE_CANARY, ArchiveEnv
from tests.integration.documents.test_blocks_api import _call, _text
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_guests_api import _invite
from tests.integration.documents.test_pages_api import _page
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker


async def _etag(env: ArchiveEnv, page_id: str) -> str:
    return (await _page(env.client, page_id)).headers["ETag"]


async def test_a_previewed_page_is_sealed_journalled_and_announced(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    _, page = await env.complete_page()
    previewed = await env.preview(page)
    done = await env.archive(page, previewed["archive_token"])

    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["page_id"], body["state"], body["number"]) == (page, "archived", 1)
    assert body["document_state"] == "archived"
    seal = body["seal"]
    assert len(seal["sealed_hash"]) == 64
    assert seal["sealed_hash_short"] == seal["sealed_hash"][:8]
    assert seal["manifest_version"] == 1
    assert seal["archived_by"]["id"] == str(people["sub-ben"])
    assert body["citation"]["text"].startswith("Fonds, page 1, archivée le ")
    assert body["citation"]["public_identifier"] is None

    (row,) = await env.rows(
        "SELECT p.state::text, p.number, p.sealed_hash, s.manifest_sha256, f.sha256,"
        " (SELECT count(*) FROM app.page_key WHERE page_id = p.id) AS keys"
        " FROM app.page p JOIN app.page_seal s ON s.page_id = p.id"
        " JOIN app.file_object f ON f.id = p.archival_file_id WHERE p.id = $1",
        UUID(page),
    )
    assert (row["state"], row["number"], row["keys"]) == ("archived", 1, 1)
    assert row["sealed_hash"] == row["manifest_sha256"] == seal["sealed_hash"]
    assert row["sha256"] == previewed["preview"]["sha256"]  # the previewed PDF is the sealed one

    events = await env.rows("SELECT event_type, payload::text FROM app.outbox_event")
    (event,) = [e for e in events if e["event_type"] == "PageArchived"]
    (owner_row,) = await env.rows("SELECT document_id FROM app.page WHERE id = $1", UUID(page))
    assert json.loads(event["payload"]) == {
        "page_id": page,
        "document_id": str(owner_row[0]),
        "number": 1,
        "sealed_hash": seal["sealed_hash"],
    }
    journal = await env.rows(
        "SELECT operation, details::text FROM app.audit_log WHERE operation = 'PAGE_ARCHIVED'"
    )
    assert len(journal) == 1
    for text in (event["payload"], journal[0]["details"], done.text):
        assert TITLE_CANARY not in text  # identifiers and metadata only (INV-6)


async def test_a_later_read_of_the_page_shows_the_same_seal_and_citation(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    _, page = await env.complete_page()
    before = (await _page(env.client, page)).json()
    assert (before["seal"], before["citation"]) == (None, None)
    assert before["can"] == {"edit": True, "archive": True, "create_erratum": False}
    done = (await env.archive(page, (await env.preview(page))["archive_token"])).json()

    after = (await _page(env.client, page)).json()
    assert after["seal"] == done["seal"]
    assert after["citation"] == done["citation"]
    assert after["can"] == {"edit": False, "archive": False, "create_erratum": True}
    english = await env.client.get(
        f"{PREFIX}/pages/{page}",
        headers=_headers("sub-ben", ORG_B) | {"Accept-Language": "en"},
    )
    assert english.json()["citation"]["text"].startswith("Fonds, page 1, archived on ")
    # H-21: another author reads the seal too, without any right to archive.
    ada = (await _page(env.client, page, "sub-ada")).json()
    assert (ada["seal"], ada["can"]["archive"]) == (done["seal"], False)
    fay = await env.client.get(f"{PREFIX}/pages/{page}", headers=_headers("sub-fay", ORG_C))
    assert fay.status_code == 404
    assert done["seal"]["sealed_hash"] not in fay.text


async def test_a_guest_edits_the_draft_but_is_not_offered_to_archive_it(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, page = await env.complete_page()
    invited = await _invite(env.client, document, user_id=str(people["sub-eve"]))
    assert invited.status_code == 201, invited.text
    seen = (await _page(env.client, page, "sub-eve")).json()
    assert seen["can"] == {"edit": True, "archive": False, "create_erratum": False}  # H-08


async def test_the_same_key_replays_the_answer_and_another_key_finds_it_sealed(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    _, page = await env.complete_page()
    token = (await env.preview(page))["archive_token"]
    first = await env.archive(page, token, key="cle-numero-une")
    again = await env.archive(page, token, key="cle-numero-une")
    assert (first.status_code, again.status_code) == (200, 200)
    assert again.json() == first.json()
    other = await env.archive(page, token, key="cle-numero-deux")
    assert (other.status_code, other.json()["code"]) == (409, "PAGE_SEALED")
    events = await env.rows("SELECT 1 FROM app.outbox_event WHERE event_type = 'PageArchived'")
    assert len(events) == 1  # one seal, one event


async def test_a_draft_that_changed_since_the_preview_is_refused_as_stale(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    _, page = await env.complete_page()
    token = (await env.preview(page))["archive_token"]
    added = await _call(
        env.client, "POST", f"/pages/{page}/blocks", await _etag(env, page), body=_text("Ajout")
    )
    assert added.status_code == 201, added.text
    refused = await env.archive(page, token)
    assert (refused.status_code, refused.json()["code"]) == (409, "ARCHIVE_TOKEN_STALE")
    # A new preview gives a token that works.
    assert (await env.archive(page, (await env.preview(page))["archive_token"])).status_code == 200


async def test_a_token_that_is_not_the_one_issued_for_this_page_and_person_is_refused(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    _, page = await env.complete_page()
    _, other = await env.complete_page()
    previewed = await env.preview(page)
    token = previewed["archive_token"]
    claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    data = {k: claims[k] for k in ("page_id", "draft_hash", "preview_sha256", "preview_file_id")}

    def forged(
        user: UUID = people["sub-ben"], ttl: timedelta = timedelta(minutes=5), **changes: str
    ) -> str:
        issued, _ = env.tokens.issue(
            ActionPurpose.ARCHIVE,
            organization_id=ORG_B,
            user_id=user,
            data=data | changes,
            ttl=ttl,
        )
        return issued

    cases = {
        "another page": await env.archive(other, token),
        "another person": await env.archive(page, forged(user=people["sub-ada"])),
        "expired": await env.archive(page, forged(ttl=timedelta(seconds=-5))),
        "another preview digest": await env.archive(page, forged(preview_sha256="0" * 64)),
        "unknown preview file": await env.archive(page, forged(preview_file_id=str(UUID(int=7)))),
        "garbage": await env.archive(page, "pas-un-jeton"),
    }
    for name, response in cases.items():
        assert response.status_code == 409, name
        assert response.json()["code"] == "ARCHIVE_TOKEN_INVALID", name
    still = await env.rows("SELECT state::text FROM app.page WHERE id = $1", UUID(page))
    assert still[0][0] == "draft"  # nothing was sealed by a refused call


async def test_the_confirmation_and_the_key_are_required(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    _, page = await env.complete_page()
    token = (await env.preview(page))["archive_token"]
    for body in ({"archive_token": token}, {"archive_token": token, "confirm": False}):
        refused = await env.archive(page, token, body=body)
        assert (refused.status_code, refused.json()["code"]) == (
            422,
            "ARCHIVE_CONFIRMATION_REQUIRED",
        )
    without_key = await env.client.post(
        f"{PREFIX}/pages/{page}/archive",
        json={"archive_token": token, "confirm": True},
        headers=_headers("sub-ben", ORG_B),
    )
    assert without_key.status_code == 428


async def test_a_page_that_is_not_visible_or_not_allowed_is_not_archived(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    _, page = await env.complete_page()
    token = (await env.preview(page))["archive_token"]
    ada = await env.archive(page, token, subject="sub-ada")  # another author's draft
    fay = await env.archive(page, token, subject="sub-fay", org=ORG_C)  # another organisation
    assert (ada.status_code, fay.status_code) == (404, 404)
    assert TITLE_CANARY not in ada.text + fay.text


async def test_pages_take_consecutive_numbers_and_an_erratum_names_the_page_it_corrects(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, first = await env.seal_one()
    _, second = await env.seal_one(document)
    _, erratum = await env.complete_page(document, title="Erratum")
    await _owner_sql(
        env.pg, ORG_B, "UPDATE app.page SET corrects_page_id = $1 WHERE id = $2",
        UUID(first), UUID(erratum),
    )  # fmt: skip
    token = (await env.preview(erratum))["archive_token"]
    done = await env.archive(erratum, token)
    assert done.status_code == 200, done.text
    numbers = await env.rows(
        "SELECT id, number FROM app.page WHERE document_id = $1 ORDER BY number", UUID(document)
    )
    assert [r["number"] for r in numbers] == [1, 2, 3]
    assert str(numbers[1]["id"]) == second
    journal = await env.rows(
        "SELECT details::text FROM app.audit_log WHERE operation = 'PAGE_ERRATUM_ADDED'"
    )
    assert json.loads(journal[0][0]) == {"corrects_page_id": first}
    assert done.json()["number"] == 3
