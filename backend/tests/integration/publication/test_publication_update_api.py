# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""`PATCH /publications/{id}`, through the real private application (E12.1c2, ADR 0085; R17,
H-03; INV-5, INV-6).

Ben is the author of the document (organisation B, `publication.authorize` on his own document);
Cleo an archivist (institutional funds only); Dan the administrator; Ada another author, who reads
the archived document (H-21) but may not authorise; Fay an author of organisation C. The
publication is written by SQL as the publisher leaves it (`test_future_pages.published`).
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.publication.test_future_pages import Published, owner_sql, published
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)

pytestmark = pytest.mark.docker

URL = f"{PREFIX}/publications"
LATER = "2099-06-30T00:00:00+00:00"


async def _online(world: World) -> Published:
    await world.page(_text("une page publiée"))
    return await published(world)


async def _etag(world: World, publication_id: UUID, subject: str = "sub-ben") -> str:
    got = await world.client.get(f"{URL}/{publication_id}", headers=_headers(subject, ORG_B))
    assert got.status_code == 200, got.text
    return got.headers["ETag"]


async def _patch(
    world: World,
    publication_id: UUID,
    body: dict[str, Any],
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    *,
    if_match: str | None = "auto",
) -> httpx.Response:
    headers = _headers(subject, org)
    if if_match == "auto":
        if_match = await _etag(world, publication_id)
    if if_match is not None:
        headers["If-Match"] = if_match
    return await world.client.patch(f"{URL}/{publication_id}", json=body, headers=headers)


async def _rows(world: World, publication_id: UUID) -> Any:
    (row,) = await world.sql(
        "SELECT p.expires_at, p.download_terms, r.expires_at AS r_expires,"
        " r.download_terms AS r_terms, r.include_future_pages"
        " FROM app.publication p JOIN app.publication_request r ON r.id = p.request_id"
        " WHERE p.id = $1",
        publication_id,
    )
    return row


async def _set_state(world: World, pub: Published, state: str) -> None:
    ended = "now()" if state in ("withdrawn", "expired") else "NULL"
    await owner_sql(
        world,
        f"UPDATE app.publication SET state = $2::app.publication_state, ended_at = {ended}"  # noqa: S608
        " WHERE id = $1",
        pub.publication_id,
        state,
    )
    await owner_sql(
        world,
        "UPDATE app.publication_request SET state = $2::app.publication_request_state"
        " WHERE id = $1",
        pub.request_id,
        state,
    )


async def test_the_author_changes_the_options_and_everything_is_traced(world: World):
    pub = await _online(world)
    before = await _etag(world, pub.publication_id)

    done = await _patch(
        world,
        pub.publication_id,
        {"expires_at": LATER, "download_terms": "download_allowed"},
        if_match=before,
    )

    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["expires_at"][:10], body["download_terms"]) == ("2099-06-30", "download_allowed")
    assert done.headers["ETag"] != before
    assert done.headers["ETag"] == await _etag(world, pub.publication_id)
    row = await _rows(world, pub.publication_id)
    # The request and the publication change together (a copy made again compares them).
    assert row["expires_at"] == row["r_expires"]
    assert row["expires_at"].isoformat()[:10] == "2099-06-30"
    assert (row["download_terms"], row["r_terms"]) == ("download_allowed", "download_allowed")
    (history,) = await world.sql(
        "SELECT actor_id, request_id, details FROM app.publication_history"
        " WHERE event = 'UPDATED' AND publication_id = $1",
        pub.publication_id,
    )
    assert history["actor_id"] == world.people["sub-ben"]
    assert history["request_id"] == pub.request_id
    details = json.loads(history["details"])
    assert set(details) == {"expires_at", "download_terms"}
    assert details["download_terms"] == {"from": "view_only", "to": "download_allowed"}
    assert details["expires_at"]["from"] is None
    assert details["expires_at"]["to"].startswith("2099-06-30")
    (journal,) = await world.sql(
        "SELECT object_type, object_id, details FROM app.audit_log"
        " WHERE operation = 'PUBLICATION_UPDATED'"
    )
    assert (journal["object_type"], journal["object_id"]) == ("publication", pub.publication_id)
    logged = json.loads(journal["details"])
    assert logged["fields"] == ["download_terms", "expires_at"]
    assert logged["state"] == "published"
    (event,) = await world.sql(
        "SELECT aggregate_id, payload FROM app.outbox_event WHERE event_type = 'PublicationUpdated'"
    )
    payload = json.loads(event["payload"])
    assert event["aggregate_id"] == pub.publication_id
    assert (payload["request_id"], payload["document_id"], payload["future_pages_on"]) == (
        str(pub.request_id),
        str(world.document),
        False,
    )


async def test_null_removes_the_end_date_and_the_future_pages_turn_on(world: World):
    await world.page(_text("une page publiée"))
    pub = await published(world, include=False)
    assert (await _patch(world, pub.publication_id, {"expires_at": LATER})).status_code == 200

    done = await _patch(
        world, pub.publication_id, {"expires_at": None, "include_future_pages": True}
    )

    assert done.status_code == 200, done.text
    assert (done.json()["expires_at"], done.json()["include_future_pages"]) == (None, True)
    row = await _rows(world, pub.publication_id)
    assert (row["expires_at"], row["r_expires"], row["include_future_pages"]) == (None, None, True)
    events = await world.sql(
        "SELECT payload FROM app.outbox_event WHERE event_type = 'PublicationUpdated'"
        " ORDER BY occurred_at, id"
    )
    assert [json.loads(e["payload"])["future_pages_on"] for e in events] == [False, True]


async def test_the_same_values_leave_no_trace(world: World):
    pub = await _online(world)
    before = await _etag(world, pub.publication_id)

    done = await _patch(world, pub.publication_id, {"download_terms": "view_only"}, if_match=before)

    assert done.status_code == 200, done.text
    assert done.headers["ETag"] == before
    assert await world.sql("SELECT 1 FROM app.publication_history WHERE event = 'UPDATED'") == []
    assert (
        await world.sql("SELECT 1 FROM app.outbox_event WHERE event_type = 'PublicationUpdated'")
        == []
    )


async def test_if_match_is_required_and_checked(world: World):
    pub = await _online(world)

    missing = await _patch(world, pub.publication_id, {"expires_at": LATER}, if_match=None)
    stale = await _patch(world, pub.publication_id, {"expires_at": LATER}, if_match='"old"')

    assert missing.status_code == 428, missing.text
    assert stale.status_code == 412, stale.text
    assert stale.json()["code"] == "VERSION_CONFLICT"
    assert (await _rows(world, pub.publication_id))["expires_at"] is None


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"expires_at": "2001-01-01T00:00:00+00:00"}, "expires_at"),
        ({"download_terms": None}, "download_terms"),
        ({"include_future_pages": None}, "include_future_pages"),
        ({"download_terms": "free"}, "download_terms"),
        ({}, "body"),
    ],
)
async def test_invalid_changes_are_refused(world: World, body: dict[str, Any], field: str):
    pub = await _online(world)

    refused = await _patch(world, pub.publication_id, body)

    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "VALIDATION_ERROR"
    assert field in json.dumps(refused.json()["errors"])
    assert await world.sql("SELECT 1 FROM app.publication_history WHERE event = 'UPDATED'") == []


async def test_an_unknown_field_is_refused(world: World):
    pub = await _online(world)

    refused = await _patch(world, pub.publication_id, {"public_title": "Autre titre"})

    assert refused.status_code == 422, refused.text


async def test_a_suspended_publication_is_changed(world: World):
    pub = await _online(world)
    await _set_state(world, pub, "suspended")

    done = await _patch(world, pub.publication_id, {"download_terms": "download_allowed"})

    assert done.status_code == 200, done.text
    assert (done.json()["state"], done.json()["download_terms"]) == (
        "suspended",
        "download_allowed",
    )
    (journal,) = await world.sql(
        "SELECT details FROM app.audit_log WHERE operation = 'PUBLICATION_UPDATED'"
    )
    assert json.loads(journal["details"])["state"] == "suspended"


@pytest.mark.parametrize("ended", ["withdrawn", "expired"])
async def test_an_ended_publication_is_never_changed(world: World, ended: str):
    pub = await _online(world)
    await _set_state(world, pub, ended)

    refused = await _patch(world, pub.publication_id, {"expires_at": LATER})

    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "PUBLICATION_INVALID_TRANSITION"
    assert (await _rows(world, pub.publication_id))["r_expires"] is None


async def test_the_administrator_and_the_archivist_of_an_institutional_fund(world: World):
    pub = await _online(world)

    by_admin = await _patch(world, pub.publication_id, {"expires_at": LATER}, "sub-dan+mfa")
    assert by_admin.status_code == 200, by_admin.text
    # Ben's own fund: the archivist does not authorise it (`404`).
    by_archivist = await _patch(
        world, pub.publication_id, {"download_terms": "download_allowed"}, "sub-cleo+mfa"
    )
    assert by_archivist.status_code == 404, by_archivist.text

    await owner_sql(
        world, "UPDATE app.document SET is_institutional = true WHERE id = $1", world.document
    )
    institutional = await _patch(
        world, pub.publication_id, {"download_terms": "download_allowed"}, "sub-cleo+mfa"
    )
    assert institutional.status_code == 200, institutional.text
    actors = await world.sql(
        "SELECT actor_id FROM app.publication_history WHERE event = 'UPDATED'"
        " ORDER BY occurred_at, id"
    )
    assert [a["actor_id"] for a in actors] == [world.people["sub-dan"], world.people["sub-cleo"]]


async def test_anyone_else_gets_a_404_and_nothing_changes(world: World):
    pub = await _online(world)
    etag = await _etag(world, pub.publication_id)

    for subject, org in (("sub-ada", ORG_B), ("sub-eve", ORG_B), ("sub-fay", ORG_C)):
        refused = await _patch(
            world, pub.publication_id, {"expires_at": LATER}, subject, org, if_match=etag
        )
        assert refused.status_code == 404, (subject, refused.text)
    unknown = await _patch(world, new_id(), {"expires_at": LATER}, if_match=etag)
    assert unknown.status_code == 404

    assert (await _rows(world, pub.publication_id))["r_expires"] is None
    assert await world.sql("SELECT 1 FROM app.publication_history WHERE event = 'UPDATED'") == []
    assert (
        await world.sql("SELECT 1 FROM app.audit_log WHERE operation = 'PUBLICATION_UPDATED'") == []
    )
