"""`POST /documents/{id}/seal` through the real private application (E8.1, P6; R9, DOM-06, DOM-09,
INV-6, INV-10; API-03). The renderer and the validator are doubles.

Canary: the title of Ben's page reaches neither the answer nor the journal nor the outbox.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.fixtures.archive_api import TITLE_CANARY, ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.integration.archiving.test_import_api import _file, _post
from tests.integration.documents.test_pages_api import _document
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker


async def _rows(env: ArchiveEnv, sql: str, *args: object) -> list[tuple[object, ...]]:
    return [tuple(r) for r in await env.rows(sql, *args)]


async def test_the_author_seals_a_document_and_nothing_can_be_added_any_more(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, _ = await env.seal_one()
    shown = await env.client.get(
        f"{PREFIX}/documents/{document}", headers=_headers("sub-ben", ORG_B)
    )
    assert shown.json()["can"]["seal"] is True

    done = await env.seal_document(document)

    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["id"], body["state"], body["page_count"]) == (document, "sealed", 1)
    assert body["sealed_by"]["id"] == str(people["sub-ben"])
    assert body["sealed_by"]["display_name"]
    state = await _rows(
        env, "SELECT state::text, sealed_by FROM app.document WHERE id = $1", UUID(document)
    )
    assert state == [("sealed", people["sub-ben"])]
    assert (
        len(await _rows(env, "SELECT 1 FROM app.audit_log WHERE operation = 'DOCUMENT_SEALED'"))
        == 1
    )
    assert (
        len(await _rows(env, "SELECT 1 FROM app.outbox_event WHERE event_type = 'DocumentSealed'"))
        == 1
    )
    for sql in (
        "SELECT 1 FROM app.audit_log WHERE details::text LIKE $1",
        "SELECT 1 FROM app.outbox_event WHERE payload::text LIKE $1",
    ):
        assert await _rows(env, sql, f"%{TITLE_CANARY}%") == []  # INV-6
    assert TITLE_CANARY not in done.text
    # INV-10, DOM-09: no page, and so no erratum, any more; the button of the screen goes.
    refused = await env.add_page(document)
    assert (refused.status_code, refused.json()["code"]) == (409, "DOCUMENT_SEALED")
    after = await env.client.get(
        f"{PREFIX}/documents/{document}", headers=_headers("sub-ben", ORG_B)
    )
    assert after.json()["can"]["seal"] is False
    assert after.json()["state"] == "sealed"
    again = await env.seal_document(document)
    assert (again.status_code, again.json()["code"]) == (409, "DOCUMENT_SEALED")


async def test_the_key_is_required_and_a_replay_seals_once(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, _ = await env.seal_one()
    shown = await env.client.get(
        f"{PREFIX}/documents/{document}", headers=_headers("sub-ben", ORG_B)
    )
    body = {"confirmation": f"SCELLER {shown.json()['slug']}"}
    missing = await env.client.post(
        f"{PREFIX}/documents/{document}/seal", json=body, headers=_headers("sub-ben", ORG_B)
    )
    assert missing.status_code == 428
    first = await env.seal_document(document, key="seal-key-00001")
    again = await env.seal_document(document, key="seal-key-00001")
    assert (first.status_code, again.status_code) == (200, 200)
    assert again.json() == first.json()
    assert (
        len(await _rows(env, "SELECT 1 FROM app.audit_log WHERE operation = 'DOCUMENT_SEALED'"))
        == 1
    )


async def test_the_confirmation_is_typed_with_the_slug(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, _ = await env.seal_one()
    for wrong in ("SCELLER", "sceller", "SCELLER autre-slug", ""):
        refused = await env.seal_document(document, confirmation=wrong)
        assert refused.status_code == 422, wrong
        assert refused.json()["code"] == "SEAL_CONFIRMATION_INVALID"
    state = await _rows(env, "SELECT state::text FROM app.document WHERE id = $1", UUID(document))
    assert state == [("archived",)]


async def test_a_draft_that_remains_is_named(archive_env: ArchiveEnv, people: dict[str, UUID]):
    env = archive_env
    document, _ = await env.seal_one()
    _, draft = await env.complete_page(document)

    refused = await env.seal_document(document)

    assert (refused.status_code, refused.json()["code"]) == (409, "DRAFT_PAGES_REMAIN")
    assert refused.json()["draft_page_ids"] == [draft]
    state = await _rows(env, "SELECT state::text FROM app.document WHERE id = $1", UUID(document))
    assert state == [("archived",)]


async def test_a_document_without_an_archived_page_is_not_sealed(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document = await _document(env.client)
    refused = await env.seal_document(document)
    assert (refused.status_code, refused.json()["code"]) == (409, "NO_ARCHIVED_PAGE")  # DOM-06


async def test_only_the_author_seals(archive_env: ArchiveEnv, people: dict[str, UUID]):
    env = archive_env
    document, _ = await env.seal_one()
    assert (await env.seal_document(document, subject="sub-cleo+mfa")).status_code == 403
    assert (
        await env.seal_document(document, org=ORG_C, confirmation="SCELLER x")
    ).status_code == 404
    unknown = await env.seal_document(str(new_id()), confirmation="SCELLER x")
    assert unknown.status_code == 404
    state = await _rows(env, "SELECT state::text FROM app.document WHERE id = $1", UUID(document))
    assert state == [("archived",)]


async def test_an_import_under_way_blocks_the_seal(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, _ = await env.seal_one()
    created = await _post(
        env.client, {"file_id": await _file(env.pg, people["sub-ben"]), "document_id": document}
    )
    assert created.status_code == 202, created.text

    refused = await env.seal_document(document)

    assert (refused.status_code, refused.json()["code"]) == (409, "IMPORT_IN_PROGRESS")
