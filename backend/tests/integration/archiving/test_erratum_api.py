"""`POST /pages/{id}/errata` and the reference shown on the corrected page (E8.2, P7; R3, DOM-03,
DOM-09, INV-4, INV-9, INV-10). The renderer and the validator are doubles.

Canary: the title of an erratum in construction reaches no other reader, neither on the page it
corrects nor in the list of pages nor on the document; the journal names identifiers only.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.integration.documents.test_blocks_api import _text
from tests.integration.documents.test_pages_api import _invite
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

ERRATUM_CANARY = "canari-e82-erratum-en-construction"


async def _erratum(
    env: ArchiveEnv,
    page_id: str,
    *,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    key: str | None = None,
    language: str | None = None,
    **body: Any,
) -> httpx.Response:
    headers = _headers(subject, org) | {"Idempotency-Key": key or str(new_id())}
    if language is not None:
        headers["Accept-Language"] = language
    return await env.client.post(f"{PREFIX}/pages/{page_id}/errata", json=body, headers=headers)


async def _get(env: ArchiveEnv, path: str, subject: str = "sub-ben") -> httpx.Response:
    return await env.client.get(f"{PREFIX}{path}", headers=_headers(subject, ORG_B))


async def _ready_for_archiving(env: ArchiveEnv, erratum: dict[str, Any]) -> None:
    """What the seven checks ask of the erratum: an author, a block, unsourced accepted."""
    changed = await env.client.patch(
        f"{PREFIX}/pages/{erratum['id']}",
        json={"author_label": "Ben", "unsourced_accepted": True},
        headers=_headers("sub-ben", ORG_B) | {"If-Match": (await _etag(env, erratum["id"]))},
    )
    assert changed.status_code == 200, changed.text
    block = await env.client.post(
        f"{PREFIX}/pages/{erratum['id']}/blocks",
        json=_text("La date exacte est 1959."),
        headers=_headers("sub-ben", ORG_B)
        | {"Idempotency-Key": str(new_id()), "If-Match": changed.headers["ETag"]},
    )
    assert block.status_code == 201, block.text


async def _etag(env: ArchiveEnv, page_id: str) -> str:
    return (await _get(env, f"/pages/{page_id}")).headers["ETag"]


async def test_an_erratum_is_a_draft_at_the_end_that_names_the_page_it_corrects(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, corrected = await env.seal_one()
    other = await env.add_page(document, title="Autre brouillon")
    assert other.status_code == 201
    assert (await _get(env, f"/pages/{corrected}")).json()["can"]["create_erratum"] is True

    created = await _erratum(env, corrected)

    assert created.status_code == 201, created.text
    body = created.json()
    assert created.headers["ETag"]
    assert (body["state"], body["number"], body["draft_position"]) == ("draft", None, 2)
    assert body["title"] == "Erratum — page 1"
    assert body["corrects_page"] == {"id": corrected, "number": 1}
    assert body["corrects_page_id"] == corrected
    assert body["errata"] == []
    assert body["can"] == {"edit": True, "archive": True, "create_erratum": False}
    journal = await env.rows(
        "SELECT details::text AS d FROM app.audit_log"
        " WHERE operation = 'PAGE_CREATED' AND object_id = $1",
        UUID(body["id"]),
    )
    assert len(journal) == 1
    assert f'"corrects_page_id": "{corrected}"' in journal[0]["d"]
    # The title is free, and the default one follows the language of the request.
    named = await _erratum(env, corrected, title="Correction de la date")
    assert named.json()["title"] == "Correction de la date"
    english = await _erratum(env, corrected, language="en", title="  ")
    assert english.json()["title"] == "Erratum — page 1"


async def test_the_reference_shows_once_the_erratum_is_archived_and_to_every_reader(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, corrected = await env.seal_one()
    created = await _erratum(env, corrected, title=ERRATUM_CANARY)
    erratum = created.json()

    # In construction: no reference, for its author as for Ada (INV-4, INV-9, H-21).
    for subject in ("sub-ben", "sub-ada"):
        page = await _get(env, f"/pages/{corrected}", subject)
        assert page.status_code == 200, (subject, page.text)
        assert page.json()["errata"] == []
    for path in (f"/pages/{corrected}", f"/documents/{document}/pages", f"/documents/{document}"):
        seen = await _get(env, path, "sub-ada")
        assert seen.status_code == 200, path
        assert ERRATUM_CANARY not in seen.text, path
        assert erratum["id"] not in seen.text, path
    assert (await _get(env, f"/pages/{erratum['id']}", "sub-ada")).status_code == 404

    await _ready_for_archiving(env, erratum)
    token = (await env.preview(erratum["id"]))["archive_token"]
    archived = await env.archive(erratum["id"], token)
    assert archived.status_code == 200, archived.text

    for subject in ("sub-ben", "sub-ada"):
        page = (await _get(env, f"/pages/{corrected}", subject)).json()
        assert page["errata"] == [{"page_id": erratum["id"], "number": 2}], subject
        shown = (await _get(env, f"/pages/{erratum['id']}", subject)).json()
        assert shown["corrects_page"] == {"id": corrected, "number": 1}, subject
        assert shown["number"] == 2
    added = await env.rows(
        "SELECT details::text AS d FROM app.audit_log WHERE operation = 'PAGE_ERRATUM_ADDED'"
    )
    assert len(added) == 1
    assert ERRATUM_CANARY not in added[0]["d"]  # INV-6: identifiers only


async def test_the_page_to_correct_is_archived_and_the_document_open(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, corrected = await env.seal_one()
    draft = (await env.add_page(document, title="Brouillon")).json()["id"]

    refused = await _erratum(env, draft)
    assert (refused.status_code, refused.json()["code"]) == (422, "ERRATUM_TARGET_INVALID")
    erratum = (await _erratum(env, corrected)).json()
    refused = await _erratum(env, erratum["id"])  # an erratum in construction is a draft
    assert (refused.status_code, refused.json()["code"]) == (422, "ERRATUM_TARGET_INVALID")

    for page in (draft, erratum["id"]):
        assert (
            await env.client.delete(
                f"{PREFIX}/pages/{page}",
                headers=_headers("sub-ben", ORG_B) | {"If-Match": await _etag(env, page)},
            )
        ).status_code == 204
    assert (await env.seal_document(document)).status_code == 200
    page = (await _get(env, f"/pages/{corrected}")).json()
    assert page["can"]["create_erratum"] is False  # DOM-09
    refused = await _erratum(env, corrected)
    assert (refused.status_code, refused.json()["code"]) == (409, "DOCUMENT_SEALED")
    count = await env.rows(
        "SELECT count(*) AS n FROM app.page WHERE document_id = $1", UUID(document)
    )
    assert count[0]["n"] == 1


async def test_who_may_prepare_an_erratum(archive_env: ArchiveEnv, people: dict[str, UUID]):
    env = archive_env
    document, corrected = await env.seal_one()

    assert (await _erratum(env, corrected, subject="sub-fay", org=ORG_C)).status_code == 404
    assert (await _erratum(env, str(new_id()))).status_code == 404
    # Ada reads the archived page of Ben (H-21) but does not write in his document.
    assert (await _get(env, f"/pages/{corrected}", "sub-ada")).json()["can"]["create_erratum"] is (
        False
    )
    assert (await _erratum(env, corrected, subject="sub-ada")).status_code == 403
    # A guest prepares an erratum (DOMAIN_MODEL §9.9); only the author archives it (H-08).
    await _invite(env.pg, document, people["sub-eve"], people["sub-ben"])
    seen = (await _get(env, f"/pages/{corrected}", "sub-eve")).json()
    assert seen["can"]["create_erratum"] is True
    prepared = await _erratum(env, corrected, subject="sub-eve")
    assert prepared.status_code == 201, prepared.text
    assert prepared.json()["can"] == {"edit": True, "archive": False, "create_erratum": False}


async def test_a_replay_creates_one_erratum(archive_env: ArchiveEnv, people: dict[str, UUID]):
    env = archive_env
    document, corrected = await env.seal_one()
    first = await _erratum(env, corrected, key="erratum-key-0001")
    again = await _erratum(env, corrected, key="erratum-key-0001")
    assert (first.status_code, again.status_code) == (201, 201)
    assert again.json() == first.json()
    count = await env.rows(
        "SELECT count(*) AS n FROM app.page WHERE corrects_page_id = $1", UUID(corrected)
    )
    assert count[0]["n"] == 1
    assert document
