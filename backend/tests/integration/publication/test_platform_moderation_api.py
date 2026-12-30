# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""`GET /platform/publications`, `POST /platform/publications/{id}/suspend` and `/resume`, through
the real private application (E13.5c, ADR 0095; API-11, H-12; INV-5, INV-6, INV-9).

Op is `platform_operator` (`+mfa`), Sup `central_supervisor`, Dan the administrator of B. The
publication is written by SQL as the publisher leaves it (`test_future_pages.published`). The
operator moderates in the chain of organisation B, as the administrator would, with
`via: "platform"`; the responses carry no document identifier and no title.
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
from tests.integration.identity.test_me_api import ORG_B, _headers, _platform_role, _user_id
from tests.integration.publication.test_future_pages import Published, published
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    OPTIONS,
    World,
    world,
)
from tests.integration.publication.test_publication_suspend_api import _end, _states

pytestmark = pytest.mark.docker

URL = f"{PREFIX}/platform/publications"
REASON = "Signalement transmis à l'exploitant de la plateforme."
OPERATOR = "sub-op+mfa"
STATE_KEYS = {"id", "request_id", "state", "ended_at"}


@pytest.fixture
async def platform(world: World) -> dict[str, UUID]:
    users = {s: await _user_id(world.sessions, s) for s in ("sub-op", "sub-sup")}
    await _platform_role(world.pg, users["sub-op"], "platform_operator")
    await _platform_role(world.pg, users["sub-sup"], "central_supervisor")
    return users


async def _act(
    world: World,
    action: str,
    publication_id: UUID | str,
    subject: str = OPERATOR,
    org: UUID | None = None,
    *,
    send_key: bool = True,
) -> httpx.Response:
    headers = _headers(subject, org)
    if send_key:
        headers["Idempotency-Key"] = str(new_id())
    body = {"reason": REASON} if action == "suspend" else None
    return await world.client.post(f"{URL}/{publication_id}/{action}", json=body, headers=headers)


async def _online(world: World) -> Published:
    await world.page(_text("une page publiée"))
    return await published(world)


def _no_content(response: httpx.Response, world: World) -> None:
    assert "document_id" not in response.text
    assert str(world.document) not in response.text
    assert OPTIONS.public_title not in response.text
    assert "Mouyondzi" not in response.text


async def _journal(world: World, operation: str) -> Any:
    (row,) = await world.sql(
        "SELECT organization_id, chain_id, actor_id, actor_role, object_id, details"
        " FROM app.audit_log WHERE operation = $1",
        operation,
    )
    return row


async def test_the_operator_finds_a_publication_in_force_by_its_slugs(
    world: World, platform: dict[str, UUID]
):
    pub = await _online(world)

    found = await world.client.get(
        URL, params={"org": "org-b", "slug": "mouyondzi"}, headers=_headers(OPERATOR)
    )

    assert found.status_code == 200, found.text
    assert found.json() == {
        "id": str(pub.publication_id),
        "org": "org-b",
        "slug": "mouyondzi",
        "state": "published",
    }
    _no_content(found, world)
    for params in ({"org": "org-b", "slug": "other"}, {"org": "org-z", "slug": "mouyondzi"}):
        missing = await world.client.get(URL, params=params, headers=_headers(OPERATOR))
        assert missing.status_code == 404, params


async def test_the_operator_suspends_then_resumes_in_the_chain_of_the_organisation(
    world: World, platform: dict[str, UUID]
):
    pub = await _online(world)
    operator = platform["sub-op"]

    done = await _act(world, "suspend", pub.publication_id)

    assert done.status_code == 202, done.text
    assert set(done.json()) == STATE_KEYS
    assert (done.json()["id"], done.json()["state"], done.json()["ended_at"]) == (
        str(pub.publication_id),
        "suspended",
        None,
    )
    _no_content(done, world)
    row = await _states(world, pub.publication_id)
    assert (row["state"], row["request_state"]) == ("suspended", "suspended")
    (history,) = await world.sql(
        "SELECT actor_id, details FROM app.publication_history WHERE event = 'SUSPENDED'"
    )
    assert history["actor_id"] == operator
    assert json.loads(history["details"]) == {"reason": REASON}
    journal = await _journal(world, "PUBLICATION_SUSPENDED")
    assert (journal["organization_id"], journal["chain_id"]) == (ORG_B, f"org:{ORG_B}")
    assert (journal["actor_id"], journal["actor_role"]) == (operator, "platform_operator")
    details = json.loads(journal["details"])
    assert (details["via"], details["reason_length"]) == ("platform", len(REASON))
    assert REASON not in journal["details"]
    assert await world.sql(
        "SELECT 1 FROM app.outbox_event WHERE event_type = 'PublicationSuspended'"
        " AND organization_id = $1",
        ORG_B,
    )

    resumed = await _act(world, "resume", pub.publication_id)

    assert resumed.status_code == 202, resumed.text
    assert set(resumed.json()) == STATE_KEYS
    assert resumed.json()["state"] == "published"
    _no_content(resumed, world)
    journal = await _journal(world, "PUBLICATION_RESUMED")
    assert (journal["chain_id"], journal["actor_role"]) == (f"org:{ORG_B}", "platform_operator")
    assert json.loads(journal["details"])["via"] == "platform"
    assert await world.sql("SELECT 1 FROM app.outbox_event WHERE event_type = 'PublicationResumed'")


async def test_an_impossible_move_is_a_409_and_an_ended_publication_a_404(
    world: World, platform: dict[str, UUID]
):
    pub = await _online(world)

    refused = await _act(world, "resume", pub.publication_id)
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "PUBLICATION_INVALID_TRANSITION"
    assert (await _act(world, "suspend", pub.publication_id)).status_code == 202
    again = await _act(world, "suspend", pub.publication_id)
    assert again.status_code == 409
    assert again.json()["code"] == "PUBLICATION_INVALID_TRANSITION"

    assert (await _act(world, "suspend", new_id())).status_code == 404
    await _end(world, pub, "withdrawn")
    for action in ("suspend", "resume"):
        assert (await _act(world, action, pub.publication_id)).status_code == 404, action
    found = await world.client.get(
        URL, params={"org": "org-b", "slug": "mouyondzi"}, headers=_headers(OPERATOR)
    )
    assert found.status_code == 404


async def test_only_the_operator_with_a_second_factor_moderates(
    world: World, platform: dict[str, UUID]
):
    pub = await _online(world)

    for subject in ("sub-dan+mfa", "sub-sup+mfa"):
        for action in ("suspend", "resume"):
            refused = await _act(world, action, pub.publication_id, subject)
            assert refused.status_code == 403, (subject, action)
        search = await world.client.get(
            URL, params={"org": "org-b", "slug": "mouyondzi"}, headers=_headers(subject)
        )
        assert search.status_code == 403, subject
    no_mfa = await _act(world, "suspend", pub.publication_id, "sub-op")
    assert no_mfa.status_code == 403
    assert no_mfa.json()["code"] == "MFA_REQUIRED"
    with_org = await _act(world, "suspend", pub.publication_id, OPERATOR, ORG_B)
    assert with_org.status_code == 422
    assert (await _act(world, "suspend", pub.publication_id, send_key=False)).status_code == 428
    # The route of the organisation: the operator is no member of B (INV-5).
    member_route = await world.client.post(
        f"{PREFIX}/publications/{pub.publication_id}/suspend",
        json={"reason": REASON},
        headers={**_headers(OPERATOR, ORG_B), "Idempotency-Key": str(new_id())},
    )
    assert member_route.status_code == 404

    assert (await _states(world, pub.publication_id))["state"] == "published"
    assert await world.sql("SELECT 1 FROM app.publication_history WHERE event = 'SUSPENDED'") == []
