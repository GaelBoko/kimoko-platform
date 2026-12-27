# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""`POST /publications/{id}/withdraw`, through the real private application (E12.1a, ADR 0083;
R17, H-23; INV-5, INV-6).

Ben is the author (organisation B), Ada another author, Cleo an archivist, Dan the administrator
(`+mfa`), Eve a plain member (then a guest contributor), Fay an author of organisation C. The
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
from tests.integration.documents.test_guests_api import _invite
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.publication.test_future_pages import Published, owner_sql, published
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)

pytestmark = pytest.mark.docker

URL = f"{PREFIX}/publications"
REASON = "Retrait demandé par la famille, contenu à revoir."


async def _withdraw(
    world: World,
    publication_id: UUID | str,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    *,
    reason: str = REASON,
    key: str | None = None,
    send_key: bool = True,
) -> httpx.Response:
    headers = _headers(subject, org)
    if send_key:
        headers["Idempotency-Key"] = key or str(new_id())
    return await world.client.post(
        f"{URL}/{publication_id}/withdraw", json={"reason": reason}, headers=headers
    )


async def _online(world: World) -> Published:
    await world.page(_text("une page publiée"))
    return await published(world)


async def _publication(world: World, publication_id: UUID) -> Any:
    (row,) = await world.sql(
        "SELECT p.state::text AS state, p.ended_at, r.state::text AS request_state"
        " FROM app.publication p JOIN app.publication_request r ON r.id = p.request_id"
        " WHERE p.id = $1",
        publication_id,
    )
    return row


async def test_the_author_withdraws_and_everything_is_traced(world: World):
    pub = await _online(world)

    done = await _withdraw(world, pub.publication_id)

    assert done.status_code == 202, done.text
    body = done.json()
    assert (body["id"], body["request_id"], body["state"]) == (
        str(pub.publication_id),
        str(pub.request_id),
        "withdrawn",
    )
    assert body["ended_at"] is not None
    row = await _publication(world, pub.publication_id)
    assert (row["state"], row["request_state"]) == ("withdrawn", "withdrawn")
    assert row["ended_at"] is not None
    (history,) = await world.sql(
        "SELECT actor_id, request_id, details FROM app.publication_history"
        " WHERE event = 'WITHDRAWN' AND publication_id = $1",
        pub.publication_id,
    )
    assert history["actor_id"] == world.people["sub-ben"]
    assert history["request_id"] == pub.request_id
    assert json.loads(history["details"]) == {"reason": REASON}
    (journal,) = await world.sql(
        "SELECT object_type, object_id, details FROM app.audit_log"
        " WHERE operation = 'PUBLICATION_WITHDRAWN'"
    )
    assert (journal["object_type"], journal["object_id"]) == ("publication", pub.publication_id)
    details = json.loads(journal["details"])
    assert details["reason_length"] == len(REASON)
    assert (details["from_state"], details["to_state"]) == ("published", "withdrawn")
    assert REASON not in journal["details"]  # the journal never holds the text
    (event,) = await world.sql(
        "SELECT aggregate_id, payload FROM app.outbox_event"
        " WHERE event_type = 'PublicationWithdrawn'"
    )
    payload = json.loads(event["payload"])
    assert event["aggregate_id"] == pub.publication_id
    assert (payload["publication_id"], payload["request_id"], payload["document_id"]) == (
        str(pub.publication_id),
        str(pub.request_id),
        str(world.document),
    )
    assert "state" not in payload


@pytest.mark.parametrize("subject", ["sub-cleo+mfa", "sub-dan+mfa"])
async def test_the_archivist_and_the_administrator_withdraw(world: World, subject: str):
    pub = await _online(world)

    done = await _withdraw(world, pub.publication_id, subject)

    assert done.status_code == 202, done.text
    (history,) = await world.sql(
        "SELECT actor_id FROM app.publication_history WHERE event = 'WITHDRAWN'"
    )
    assert history["actor_id"] == world.people[subject.removesuffix("+mfa")]


async def test_anyone_else_gets_a_404_and_nothing_moves(world: World):
    pub = await _online(world)
    invited = await _invite(world.client, str(world.document), user_id=str(world.people["sub-eve"]))
    assert invited.status_code == 201, invited.text

    for subject, org in (("sub-ada", ORG_B), ("sub-eve", ORG_B), ("sub-fay", ORG_C)):
        refused = await _withdraw(world, pub.publication_id, subject, org)
        assert refused.status_code == 404, subject
    assert (await _withdraw(world, new_id())).status_code == 404

    row = await _publication(world, pub.publication_id)
    assert (row["state"], row["request_state"]) == ("published", "published")
    assert await world.sql("SELECT 1 FROM app.publication_history WHERE event = 'WITHDRAWN'") == []
    assert (
        await world.sql("SELECT 1 FROM app.outbox_event WHERE event_type = 'PublicationWithdrawn'")
        == []
    )


async def test_the_key_is_required_and_the_reason_is_10_to_1000_characters(world: World):
    pub = await _online(world)

    missing = await _withdraw(world, pub.publication_id, send_key=False)
    assert missing.status_code == 428
    for reason in ("court", "x" * 1001, " " * 30):
        refused = await _withdraw(world, pub.publication_id, reason=reason)
        assert refused.status_code == 422, reason
        assert refused.json()["code"] == "VALIDATION_ERROR"
        assert [e["field"] for e in refused.json()["errors"]] == ["reason"]
    assert (await _publication(world, pub.publication_id))["state"] == "published"


async def test_a_suspended_publication_is_withdrawn(world: World):
    pub = await _online(world)
    await owner_sql(
        world, "UPDATE app.publication SET state = 'suspended' WHERE id = $1", pub.publication_id
    )
    await owner_sql(
        world,
        "UPDATE app.publication_request SET state = 'suspended' WHERE id = $1",
        pub.request_id,
    )

    done = await _withdraw(world, pub.publication_id)

    assert done.status_code == 202, done.text
    row = await _publication(world, pub.publication_id)
    assert (row["state"], row["request_state"]) == ("withdrawn", "withdrawn")
    (journal,) = await world.sql(
        "SELECT details FROM app.audit_log WHERE operation = 'PUBLICATION_WITHDRAWN'"
    )
    assert json.loads(journal["details"])["from_state"] == "suspended"


@pytest.mark.parametrize("ended", ["withdrawn", "expired"])
async def test_an_ended_publication_is_not_withdrawn_again(world: World, ended: str):
    pub = await _online(world)
    await owner_sql(
        world,
        "UPDATE app.publication SET state = $2::app.publication_state, ended_at = now()"
        " WHERE id = $1",
        pub.publication_id,
        ended,
    )
    await owner_sql(
        world,
        "UPDATE app.publication_request SET state = $2::app.publication_request_state"
        " WHERE id = $1",
        pub.request_id,
        ended,
    )

    refused = await _withdraw(world, pub.publication_id)

    assert refused.status_code == 409
    assert refused.json()["code"] == "PUBLICATION_INVALID_TRANSITION"


async def test_a_replay_with_the_same_key_gives_the_same_answer(world: World):
    pub = await _online(world)
    key = str(new_id())

    first = await _withdraw(world, pub.publication_id, key=key)
    again = await _withdraw(world, pub.publication_id, key=key)

    assert (first.status_code, again.status_code) == (202, 202)
    assert again.json() == first.json()
    history = "SELECT 1 FROM app.publication_history WHERE event = 'WITHDRAWN'"
    events = "SELECT 1 FROM app.outbox_event WHERE event_type = 'PublicationWithdrawn'"
    assert (len(await world.sql(history)), len(await world.sql(events))) == (1, 1)
