"""`/publication-requests` through the real private application (E10.2b; P5, R14, DOM-07, API-04,
API-14; INV-3, INV-4, INV-5, INV-6, INV-9, INV-12).

Ben is the author of the document (organisation B); Ada is another author, Cleo an archivist, Dan
an administrator, Fay an author of organisation C. Only Ben may ask: everyone else gets a `404`.
Canary: a string placed in a block of a page must not leave through the list, the warnings or the
journal.
"""

# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    CANARY,
    World,
    _text,
    world,
)

pytestmark = pytest.mark.docker
# `world` is the fixture of the service tests, imported by name: ruff reads it as redefined (F811).

BASE = f"{PREFIX}/publication-requests"
TITLE = "Mouyondzi, mémoire du village"


def _body(document: UUID, *scope: dict[str, Any], **more: object) -> dict[str, Any]:
    return {
        "document_id": str(document),
        "scope": list(scope) or [{"type": "document"}],
        "public_title": TITLE,
    } | more


async def _post(
    world: World, body: dict[str, Any], subject: str = "sub-ben", org: UUID = ORG_B
) -> httpx.Response:
    return await world.client.post(
        BASE, json=body, headers=_headers(subject, org) | {"Idempotency-Key": str(new_id())}
    )


async def _action(
    world: World, request_id: str, action: str, subject: str = "sub-ben", org: UUID = ORG_B
) -> httpx.Response:
    return await world.client.post(
        f"{BASE}/{request_id}/{action}",
        headers=_headers(subject, org) | {"Idempotency-Key": str(new_id())},
    )


async def _get(world: World, request_id: str, subject: str = "sub-ben", org: UUID = ORG_B):
    return await world.client.get(f"{BASE}/{request_id}", headers=_headers(subject, org))


async def test_create_returns_the_resolved_scope_and_the_warnings(world: World):
    one, _ = await world.page(_text("un"), _text(CANARY))
    two, (open_block, _sacred) = await world.page(
        _text("deux"), _text("sacré", sensitivity="sacred")
    )
    await world.page(_text("brouillon"), archived=False)

    created = await _post(world, _body(world.document, include_future_pages=False))

    assert created.status_code == 201, created.text
    body = created.json()
    assert body["state"] == "draft"
    assert created.headers["etag"].startswith('"')
    assert body["resolved_scope"] == {
        "pages": [
            {"page_id": str(one), "number": 1, "blocks": "all"},
            {"page_id": str(two), "number": 2, "blocks": [str(open_block)]},
        ],
        "excluded_pages": [],
        "future_pages_included": False,
    }
    assert {w["code"]: w["count"] for w in body["warnings"]} == {
        "UNSOURCED_BLOCKS": 3,
        "SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT": 1,
    }
    assert body["can"] == {
        "update": True,
        "submit": True,
        "cancel": True,
        "authorize": False,
        "recheck": False,
    }
    assert body["scope_error"] is None


async def test_excluded_pages_are_named_by_number(world: World):
    await world.page(_text("un"))
    two, _ = await world.page(_text("deux"))
    created = await _post(
        world,
        _body(
            world.document,
            {"type": "document"},
            {"type": "page", "page_id": str(two), "excluded": True},
        ),
    )
    assert created.status_code == 201, created.text
    assert created.json()["resolved_scope"]["excluded_pages"] == [2]


async def test_create_refusals(world: World):
    page, _ = await world.page(_text("un"))
    draft, (draft_block,) = await world.page(_text("brouillon"), archived=False)
    _, (sacred,) = await world.page(_text("sacré", sensitivity="sacred"))

    named_draft = await _post(
        world, _body(world.document, {"type": "document"}, {"type": "page", "page_id": str(draft)})
    )
    assert (named_draft.status_code, named_draft.json()["code"]) == (422, "SCOPE_NOT_ARCHIVED")
    assert named_draft.json()["page_ids"] == [str(draft)]

    named_sacred = await _post(
        world,
        _body(world.document, {"type": "document"}, {"type": "block", "block_id": str(sacred)}),
    )
    assert (named_sacred.status_code, named_sacred.json()["code"]) == (
        422,
        "SACRED_NOT_PUBLISHABLE",
    )

    no_document = await _post(world, _body(world.document, {"type": "page", "page_id": str(page)}))
    assert no_document.status_code == 422
    assert no_document.json()["errors"][0]["field"] == "scope"
    assert draft_block  # the draft block stays out of the scope above


async def test_only_the_author_of_the_document_reaches_it(world: World):
    await world.page(_text("un"))
    body = _body(world.document)
    for subject, org in (
        ("sub-ada", ORG_B),
        ("sub-cleo+mfa", ORG_B),
        ("sub-dan+mfa", ORG_B),
        ("sub-fay", ORG_C),
    ):
        refused = await _post(world, body, subject, org)
        assert refused.status_code == 404, (subject, refused.text)

    created = await _post(world, body)
    request_id = created.json()["id"]
    for subject, org in (
        ("sub-ada", ORG_B),
        ("sub-cleo+mfa", ORG_B),
        ("sub-dan+mfa", ORG_B),
        ("sub-fay", ORG_C),
    ):
        read = await _get(world, request_id, subject, org)
        # The administrator may authorise, so reads (ADR 0061); nothing else of the author's.
        assert read.status_code == (200 if subject == "sub-dan+mfa" else 404), subject
        for action in ("submit", "cancel"):
            assert (await _action(world, request_id, action, subject, org)).status_code == 404
        patched = await world.client.patch(
            f"{BASE}/{request_id}",
            json={"public_title": "x"},
            headers=_headers(subject, org) | {"If-Match": created.headers["etag"]},
        )
        assert patched.status_code == 404
        listed = await world.client.get(BASE, headers=_headers(subject, org))
        assert listed.status_code == 200
        assert listed.json()["items"] == []


async def test_patch_needs_if_match_and_replaces_scope_and_options(world: World):
    await world.page(_text("un"))
    two, _ = await world.page(_text("deux"))
    created = await _post(world, _body(world.document, public_description="Un village"))
    request_id, etag = created.json()["id"], created.headers["etag"]
    headers = _headers("sub-ben", ORG_B)

    missing = await world.client.patch(
        f"{BASE}/{request_id}", json={"public_title": "T"}, headers=headers
    )
    assert (missing.status_code, missing.json()["code"]) == (428, "PRECONDITION_REQUIRED")
    stale = await world.client.patch(
        f"{BASE}/{request_id}", json={"public_title": "T"}, headers=headers | {"If-Match": '"x"'}
    )
    assert (stale.status_code, stale.json()["code"]) == (412, "VERSION_CONFLICT")

    patched = await world.client.patch(
        f"{BASE}/{request_id}",
        json={
            "public_title": "Autre titre",
            "public_description": None,
            "scope": [
                {"type": "document"},
                {"type": "page", "page_id": str(two), "excluded": True},
            ],
        },
        headers=headers | {"If-Match": etag},
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert (body["public_title"], body["public_description"]) == ("Autre titre", None)
    assert body["resolved_scope"]["excluded_pages"] == [2]
    assert patched.headers["etag"] != etag

    null_title = await world.client.patch(
        f"{BASE}/{request_id}",
        json={"public_title": None},
        headers=headers | {"If-Match": patched.headers["etag"]},
    )
    assert null_title.status_code == 422


async def test_submit_freezes_the_request_and_cancel_ends_it(world: World):
    await world.page(_text("un"))
    created = await _post(world, _body(world.document))
    request_id = created.json()["id"]

    submitted = await _action(world, request_id, "submit")
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["state"] == "awaiting_authorization"
    assert submitted.json()["can"] == {
        "update": False,
        "submit": False,
        "cancel": True,
        "authorize": True,
        "recheck": False,
    }

    patched = await world.client.patch(
        f"{BASE}/{request_id}",
        json={"public_title": "x"},
        headers=_headers("sub-ben", ORG_B) | {"If-Match": submitted.headers["etag"]},
    )
    assert (patched.status_code, patched.json()["code"]) == (409, "PUBLICATION_INVALID_TRANSITION")
    again = await _action(world, request_id, "submit")
    assert (again.status_code, again.json()["code"]) == (409, "PUBLICATION_INVALID_TRANSITION")

    cancelled = await _action(world, request_id, "cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["state"] == "cancelled"
    assert cancelled.json()["resolved_scope"] is None
    assert cancelled.json()["can"] == {
        "update": False,
        "submit": False,
        "cancel": False,
        "authorize": False,
        "recheck": False,
    }
    assert (await _action(world, request_id, "cancel")).status_code == 409


async def test_actions_are_idempotent(world: World):
    await world.page(_text("un"))
    headers = _headers("sub-ben", ORG_B) | {"Idempotency-Key": str(new_id())}
    body = _body(world.document)
    first = await world.client.post(BASE, json=body, headers=headers)
    replay = await world.client.post(BASE, json=body, headers=headers)
    assert (first.status_code, replay.status_code) == (201, 201)
    assert replay.json()["id"] == first.json()["id"]

    key = {"Idempotency-Key": str(new_id())}
    submit = await world.client.post(
        f"{BASE}/{first.json()['id']}/submit", headers=_headers("sub-ben", ORG_B) | key
    )
    again = await world.client.post(
        f"{BASE}/{first.json()['id']}/submit", headers=_headers("sub-ben", ORG_B) | key
    )
    assert (submit.status_code, again.status_code) == (200, 200)
    rows = await world.sql("SELECT 1 FROM app.audit_log WHERE operation = 'PUBLICATION_SUBMITTED'")
    assert len(rows) == 1


async def test_submit_refuses_a_scope_that_no_longer_resolves(world: World):
    page, _ = await world.page(_text("un"))
    created = await _post(
        world,
        _body(
            world.document,
            {"type": "document"},
            {"type": "page", "page_id": str(page), "excluded": True},
        ),
    )
    request_id = created.json()["id"]
    empty = await _action(world, request_id, "submit")
    assert empty.status_code == 422
    assert empty.json()["errors"][0]["field"] == "scope"


async def test_a_list_filters_and_pages_and_stays_private(world: World):
    await world.page(_text(CANARY))
    first = (await _post(world, _body(world.document))).json()["id"]
    second = (await _post(world, _body(world.document))).json()["id"]
    await _action(world, first, "cancel")
    headers = _headers("sub-ben", ORG_B)

    everything = await world.client.get(
        BASE, params={"document_id": str(world.document)}, headers=headers
    )
    assert [item["id"] for item in everything.json()["items"]] == [second, first]
    assert CANARY not in everything.text

    cancelled = await world.client.get(BASE, params={"state": "cancelled"}, headers=headers)
    assert [item["id"] for item in cancelled.json()["items"]] == [first]
    bad = await world.client.get(BASE, params={"state": "nope"}, headers=headers)
    assert bad.status_code == 422

    page_one = await world.client.get(BASE, params={"limit": 1}, headers=headers)
    token = page_one.json()["next_cursor"]
    assert token is not None
    page_two = await world.client.get(BASE, params={"limit": 1, "cursor": token}, headers=headers)
    assert [i["id"] for i in page_two.json()["items"]] == [first]
    assert page_two.json()["next_cursor"] is None
    other = await world.client.get(
        BASE, params={"limit": 1, "state": "draft", "cursor": token}, headers=headers
    )
    assert other.status_code == 400  # a cursor belongs to its filters


async def test_canary_does_not_leave_through_warnings_or_journal(world: World):
    await world.page(_text(CANARY), _text("réservé", sensitivity="restricted"))
    created = await _post(world, _body(world.document))
    request_id = created.json()["id"]
    await _action(world, request_id, "submit")
    read = await _get(world, request_id)
    assert CANARY not in read.text
    assert CANARY not in created.text
    for table in ("audit_log", "outbox_event"):
        rows = await world.sql(f"SELECT t::text FROM app.{table} t")  # noqa: S608
        assert all(CANARY not in row[0] for row in rows), table
