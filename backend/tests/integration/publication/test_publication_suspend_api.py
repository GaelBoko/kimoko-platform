# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""`POST /publications/{id}/suspend` and `/resume`, through the real private application (E12.1b,
ADR 0084; R17, DOM-11, H-12; INV-5, INV-6).

Dan is the administrator of organisation B (`+mfa`); Ben the author, Cleo an archivist, Fay an
author of organisation C: they all get a `404`. The publication is written by SQL as the
publisher leaves it (`test_future_pages.published`).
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
REASON = "Signalement d'un contenu à vérifier par la modération."
ADMIN = "sub-dan+mfa"


async def _act(
    world: World,
    action: str,
    publication_id: UUID | str,
    subject: str = ADMIN,
    org: UUID = ORG_B,
    *,
    reason: str | None = REASON,
    key: str | None = None,
    send_key: bool = True,
) -> httpx.Response:
    headers = _headers(subject, org)
    if send_key:
        headers["Idempotency-Key"] = key or str(new_id())
    body = {"reason": reason} if action == "suspend" else None
    return await world.client.post(f"{URL}/{publication_id}/{action}", json=body, headers=headers)


async def _online(world: World) -> Published:
    await world.page(_text("une page publiée"))
    return await published(world)


async def _states(world: World, publication_id: UUID) -> Any:
    (row,) = await world.sql(
        "SELECT p.state::text AS state, p.ended_at, r.state::text AS request_state"
        " FROM app.publication p JOIN app.publication_request r ON r.id = p.request_id"
        " WHERE p.id = $1",
        publication_id,
    )
    return row


async def test_the_administrator_suspends_and_everything_is_traced(world: World):
    pub = await _online(world)

    done = await _act(world, "suspend", pub.publication_id)

    assert done.status_code == 202, done.text
    body = done.json()
    assert (body["id"], body["request_id"], body["state"], body["ended_at"]) == (
        str(pub.publication_id),
        str(pub.request_id),
        "suspended",
        None,
    )
    row = await _states(world, pub.publication_id)
    assert (row["state"], row["request_state"], row["ended_at"]) == ("suspended", "suspended", None)
    (history,) = await world.sql(
        "SELECT actor_id, request_id, details FROM app.publication_history"
        " WHERE event = 'SUSPENDED' AND publication_id = $1",
        pub.publication_id,
    )
    assert history["actor_id"] == world.people["sub-dan"]
    assert history["request_id"] == pub.request_id
    assert json.loads(history["details"]) == {"reason": REASON}
    (journal,) = await world.sql(
        "SELECT object_type, object_id, details FROM app.audit_log"
        " WHERE operation = 'PUBLICATION_SUSPENDED'"
    )
    assert (journal["object_type"], journal["object_id"]) == ("publication", pub.publication_id)
    details = json.loads(journal["details"])
    assert details["reason_length"] == len(REASON)
    assert (details["from_state"], details["to_state"]) == ("published", "suspended")
    assert REASON not in journal["details"]  # the journal never holds the text
    (event,) = await world.sql(
        "SELECT aggregate_id, payload FROM app.outbox_event"
        " WHERE event_type = 'PublicationSuspended'"
    )
    payload = json.loads(event["payload"])
    assert event["aggregate_id"] == pub.publication_id
    assert (payload["publication_id"], payload["request_id"], payload["document_id"]) == (
        str(pub.publication_id),
        str(pub.request_id),
        str(world.document),
    )


async def test_the_administrator_resumes_and_it_is_journalled(world: World):
    """DOM-11: the resumption is journalled (`PUBLICATION_RESUMED`)."""
    pub = await _online(world)
    assert (await _act(world, "suspend", pub.publication_id)).status_code == 202

    done = await _act(world, "resume", pub.publication_id)

    assert done.status_code == 202, done.text
    assert (done.json()["state"], done.json()["ended_at"]) == ("published", None)
    row = await _states(world, pub.publication_id)
    assert (row["state"], row["request_state"], row["ended_at"]) == ("published", "published", None)
    (history,) = await world.sql(
        "SELECT actor_id, details FROM app.publication_history WHERE event = 'RESUMED'"
    )
    assert history["actor_id"] == world.people["sub-dan"]
    assert json.loads(history["details"]) == {}
    (journal,) = await world.sql(
        "SELECT object_id, details FROM app.audit_log WHERE operation = 'PUBLICATION_RESUMED'"
    )
    assert journal["object_id"] == pub.publication_id
    details = json.loads(journal["details"])
    assert (details["from_state"], details["to_state"]) == ("suspended", "published")
    (event,) = await world.sql(
        "SELECT aggregate_id FROM app.outbox_event WHERE event_type = 'PublicationResumed'"
    )
    assert event["aggregate_id"] == pub.publication_id


async def test_anyone_but_the_administrator_gets_a_404_and_nothing_moves(world: World):
    pub = await _online(world)

    for subject, org in (("sub-ben", ORG_B), ("sub-cleo+mfa", ORG_B), ("sub-fay", ORG_C)):
        refused = await _act(world, "suspend", pub.publication_id, subject, org)
        assert refused.status_code == 404, subject
    assert (await _act(world, "suspend", new_id())).status_code == 404

    assert (await _states(world, pub.publication_id))["state"] == "published"
    assert await world.sql("SELECT 1 FROM app.publication_history WHERE event = 'SUSPENDED'") == []

    assert (await _act(world, "suspend", pub.publication_id)).status_code == 202
    for subject, org in (("sub-ben", ORG_B), ("sub-cleo+mfa", ORG_B), ("sub-fay", ORG_C)):
        refused = await _act(world, "resume", pub.publication_id, subject, org)
        assert refused.status_code == 404, subject
    assert (await _states(world, pub.publication_id))["state"] == "suspended"
    assert (
        await world.sql("SELECT 1 FROM app.outbox_event WHERE event_type = 'PublicationResumed'")
        == []
    )


async def test_the_key_is_required_and_the_reason_is_10_to_1000_characters(world: World):
    pub = await _online(world)

    assert (await _act(world, "suspend", pub.publication_id, send_key=False)).status_code == 428
    assert (await _act(world, "resume", pub.publication_id, send_key=False)).status_code == 428
    for reason in ("court", "x" * 1001, " " * 30):
        refused = await _act(world, "suspend", pub.publication_id, reason=reason)
        assert refused.status_code == 422, reason
        assert [e["field"] for e in refused.json()["errors"]] == ["reason"]
    assert (await _states(world, pub.publication_id))["state"] == "published"


async def _end(world: World, pub: Published, state: str) -> None:
    await owner_sql(
        world,
        "UPDATE app.publication SET state = $2::app.publication_state, ended_at = now()"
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


@pytest.mark.parametrize("ended", ["withdrawn", "expired"])
async def test_an_ended_publication_is_neither_suspended_nor_resumed(world: World, ended: str):
    pub = await _online(world)
    await _end(world, pub, ended)

    for action in ("suspend", "resume"):
        refused = await _act(world, action, pub.publication_id)
        assert refused.status_code == 409, action
        problem = refused.json()
        assert problem["code"] == "PUBLICATION_INVALID_TRANSITION"
        assert problem["from"] == ended


async def test_suspend_twice_or_resume_a_published_one_is_refused(world: World):
    pub = await _online(world)

    not_suspended = await _act(world, "resume", pub.publication_id)
    assert not_suspended.status_code == 409
    assert (not_suspended.json()["from"], not_suspended.json()["to"]) == ("published", "published")
    assert (await _act(world, "suspend", pub.publication_id)).status_code == 202
    again = await _act(world, "suspend", pub.publication_id)
    assert again.status_code == 409
    assert (again.json()["from"], again.json()["to"]) == ("suspended", "suspended")


async def test_a_suspended_publication_is_withdrawn_with_its_end(world: World):
    pub = await _online(world)
    assert (await _act(world, "suspend", pub.publication_id)).status_code == 202

    done = await world.client.post(
        f"{URL}/{pub.publication_id}/withdraw",
        json={"reason": "Retrait après modération, définitif."},
        headers={**_headers(ADMIN, ORG_B), "Idempotency-Key": str(new_id())},
    )

    assert done.status_code == 202, done.text
    row = await _states(world, pub.publication_id)
    assert (row["state"], row["request_state"]) == ("withdrawn", "withdrawn")
    assert row["ended_at"] is not None


@pytest.mark.parametrize("action", ["suspend", "resume"])
async def test_a_replay_with_the_same_key_gives_the_same_answer(world: World, action: str):
    pub = await _online(world)
    if action == "resume":
        assert (await _act(world, "suspend", pub.publication_id)).status_code == 202
    key = str(new_id())

    first = await _act(world, action, pub.publication_id, key=key)
    again = await _act(world, action, pub.publication_id, key=key)

    assert (first.status_code, again.status_code) == (202, 202)
    assert again.json() == first.json()
    event = "PublicationSuspended" if action == "suspend" else "PublicationResumed"
    events = await world.sql("SELECT 1 FROM app.outbox_event WHERE event_type = $1", event)
    assert len(events) == 1
