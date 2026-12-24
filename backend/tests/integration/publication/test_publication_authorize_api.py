# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""`authorize`, `recheck` and the campaign they start, through the real private application
(E10.3b; R14, DOM-07, API-04; INV-3, INV-5, INV-6, INV-11, DB-17).

Ben is the author (organisation B); Ada another author, Cleo an archivist and Dan the
administrator (both with a second factor, `+mfa`), Fay an author of organisation C. The handler of
`PublicationAuthorized` is run the way the worker does (`run_handler`).
"""

from __future__ import annotations

import json
from typing import Any, cast
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.config import WorkerSettings
from kimoko.core.handlers import run_handler
from kimoko.core.ids import new_id
from kimoko.core.jobs import JobResources
from kimoko.main_api import PREFIX
from kimoko.modules.publication import handlers
from kimoko.modules.publication.domain.request_state import RequestState
from kimoko.modules.publication.events import PublicationAuthorized, PublicationRecheckRequested
from kimoko.modules.publication.services import campaigns
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    CANARY,
    World,
    _text,
    world,
)

pytestmark = pytest.mark.docker

BASE = f"{PREFIX}/publication-requests"
DECLARATION = {"declaration_version": "2026-11", "declaration_accepted": True}


def _body(world: World, **more: object) -> dict[str, Any]:
    return {
        "document_id": str(world.document),
        "scope": [{"type": "document"}],
        "public_title": "Mouyondzi",
        "license": "CC-BY-NC-4.0",
    } | more


async def _submitted(world: World, **more: object) -> str:
    created = await world.client.post(
        BASE,
        json=_body(world, **more),
        headers=_headers("sub-ben", ORG_B) | {"Idempotency-Key": str(new_id())},
    )
    assert created.status_code == 201, created.text
    request_id = created.json()["id"]
    submitted = await _post(world, request_id, "submit")
    assert submitted.status_code == 200, submitted.text
    return str(request_id)


async def _post(
    world: World,
    request_id: str,
    action: str,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    body: dict[str, Any] | None = None,
    *,
    key: bool = True,
) -> httpx.Response:
    headers = _headers(subject, org) | ({"Idempotency-Key": str(new_id())} if key else {})
    return await world.client.post(f"{BASE}/{request_id}/{action}", json=body, headers=headers)


async def _authorize(world: World, request_id: str, subject: str = "sub-ben", **kw: Any):
    return await _post(world, request_id, "authorize", subject, body=DECLARATION, **kw)


async def _run_checks(
    world: World, sessions: async_sessionmaker[AsyncSession], resources: JobResources | None = None
) -> int:
    """Run the handlers of the checks asked for and not yet handled; how many ran."""
    ran = 0
    for event_type, event, name, body in (
        (
            "PublicationAuthorized",
            PublicationAuthorized,
            "publication.on_authorized",
            handlers.on_authorized,
        ),
        (
            "PublicationRecheckRequested",
            PublicationRecheckRequested,
            "publication.on_recheck_requested",
            handlers.on_recheck_requested,
        ),
    ):
        rows = await world.sql(
            "SELECT id FROM app.outbox_event WHERE event_type = $1 ORDER BY occurred_at", event_type
        )
        for row in rows:
            ran += await run_handler(
                sessions,
                handler=name,
                event=event,
                body=body,
                event_id=str(row[0]),
                event_type=event_type,
                organization_id=str(ORG_B),
                resources=resources or JobResources(sessions),
            )
    return ran


async def _ready_events(world: World) -> list[dict[str, Any]]:
    """The payloads of the `PublicationReady` in the outbox (E11.3b1, ADR 0072)."""
    rows = await world.sql(
        "SELECT payload::text FROM app.outbox_event WHERE event_type = 'PublicationReady'"
        " ORDER BY occurred_at"
    )
    return [cast(dict[str, Any], json.loads(row[0])) for row in rows]


async def _get(world: World, request_id: str, subject: str = "sub-ben", org: UUID = ORG_B):
    return await world.client.get(f"{BASE}/{request_id}", headers=_headers(subject, org))


async def test_authorize_opens_the_checks_and_the_handler_fills_them(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    await world.page(_text("un"), _text(CANARY))
    request_id = await _submitted(world)

    accepted = await _authorize(world, request_id)

    assert accepted.status_code == 202, accepted.text
    body = accepted.json()
    assert (body["id"], body["state"]) == (request_id, "checking")
    assert accepted.headers["location"] == f"/api/v1/publication-requests/{request_id}"
    waiting = (await _get(world, request_id)).json()
    assert waiting["state"] == "checking"
    assert waiting["last_check_run"]["id"] == body["check_run_id"]
    assert waiting["last_check_run"]["finished_at"] is None
    assert waiting["last_check_run"]["results"] == []
    assert waiting["last_check_run"]["ready"] is False

    assert await _run_checks(world, sessions) == 1
    assert await _run_checks(world, sessions) == 0  # claimed: an event is handled once

    done = (await _get(world, request_id)).json()
    assert done["state"] == "needs_correction"  # INV-11: the tools are E10.3c
    run = done["last_check_run"]
    assert run["id"] == body["check_run_id"]
    assert run["finished_at"] is not None
    assert run["engine_version"] == "1.0.0"
    assert run["ready"] is False
    by_code = {r["policy_code"]: r for r in run["results"]}
    assert by_code["integrity.archived"]["outcome"] == "passed"
    assert by_code["integrity.archived"]["target"] == {
        "type": "request",
        "number": None,
        "page_number": None,
        "block_position": None,
    }
    assert by_code["security.formats"]["outcome"] == "skipped"
    assert by_code["security.formats"]["details"] == {"reason": "NOT_AVAILABLE"}
    assert by_code["sources.unsourced"]["details"] == {"unsourced_blocks": 2}
    assert done["can"]["recheck"] is True
    assert done["can"]["authorize"] is False
    assert CANARY not in str(done)
    assert await _ready_events(world) == []  # not `ready`: the publisher is not called


async def test_the_declaration_the_licence_and_the_state_are_checked(world: World):
    await world.page(_text("un"))
    request_id = await _submitted(world)

    no_key = await _post(world, request_id, "authorize", body=DECLARATION, key=False)
    assert (no_key.status_code, no_key.json()["code"]) == (428, "IDEMPOTENCY_KEY_REQUIRED")
    for wrong in (
        {"declaration_version": "2026-11", "declaration_accepted": False},
        {"declaration_version": "2020-01", "declaration_accepted": True},
    ):
        refused = await _post(world, request_id, "authorize", body=wrong)
        assert (refused.status_code, refused.json()["code"]) == (422, "DECLARATION_REQUIRED")
    assert (await _get(world, request_id)).json()["state"] == "awaiting_authorization"

    draft = await world.client.post(
        BASE,
        json=_body(world, license=None),
        headers=_headers("sub-ben", ORG_B),
    )
    draft_id = draft.json()["id"]
    early = await _authorize(world, draft_id)
    assert (early.status_code, early.json()["code"]) == (409, "PUBLICATION_INVALID_TRANSITION")
    await _post(world, draft_id, "submit")
    unlicensed = await _authorize(world, draft_id)
    assert (unlicensed.status_code, unlicensed.json()["code"]) == (422, "RIGHTS_REQUIRED")

    assert (await _authorize(world, request_id)).status_code == 202
    again = await _authorize(world, request_id)
    assert (again.status_code, again.json()["code"]) == (409, "PUBLICATION_INVALID_TRANSITION")


async def test_who_may_authorize(world: World):
    await world.page(_text("un"))
    request_id = await _submitted(world)

    for subject, org in (("sub-ada", ORG_B), ("sub-fay", ORG_C), ("sub-cleo+mfa", ORG_B)):
        refused = await _post(world, request_id, "authorize", subject, org, DECLARATION)
        assert refused.status_code == 404, subject  # not institutional: not the archivist's
        assert (await _get(world, request_id, subject, org)).status_code == 404
        assert (await _post(world, request_id, "recheck", subject, org)).status_code == 404

    no_factor = await _authorize(world, request_id, "sub-dan")
    assert (no_factor.status_code, no_factor.json()["code"]) == (403, "MFA_REQUIRED")
    seen = await _get(world, request_id, "sub-dan+mfa")
    assert seen.status_code == 200
    assert seen.json()["can"]["authorize"] is True

    accepted = await _authorize(world, request_id, "sub-dan+mfa")
    assert accepted.status_code == 202, accepted.text
    rows = await world.sql(
        "SELECT authorized_by, authorized_role, declaration_version"
        " FROM app.publication_authorization"
    )
    assert [tuple(r) for r in rows] == [(world.people["sub-dan"], "org_admin", "2026-11")]


async def test_the_author_authorizes_in_the_author_role_and_it_is_journalled(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    await world.page(_text(CANARY))
    request_id = await _submitted(world)
    await _authorize(world, request_id)
    await _run_checks(world, sessions)

    rows = await world.sql("SELECT authorized_role FROM app.publication_authorization")
    assert [r[0] for r in rows] == ["author"]
    journal = await world.sql(
        "SELECT operation FROM app.audit_log WHERE object_id = $1 ORDER BY seq", UUID(request_id)
    )
    assert [r[0] for r in journal] == [
        "PUBLICATION_REQUESTED",
        "PUBLICATION_SUBMITTED",
        "PUBLICATION_AUTHORIZED",
        "PUBLICATION_CHECKED",
    ]
    for table in ("audit_log", "outbox_event", "publication_check_result"):
        found = await world.sql(f"SELECT t::text FROM app.{table} t")  # noqa: S608
        assert all(CANARY not in row[0] for row in found), table


async def test_recheck_opens_a_new_campaign_and_keeps_the_first(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    await world.page(_text("un"))
    request_id = await _submitted(world)
    early = await _post(world, request_id, "recheck")
    assert (early.status_code, early.json()["code"]) == (409, "PUBLICATION_INVALID_TRANSITION")
    first = (await _authorize(world, request_id)).json()["check_run_id"]
    await _run_checks(world, sessions)

    again = await _post(world, request_id, "recheck")

    assert again.status_code == 202, again.text
    assert again.json()["state"] == "checking"
    second = again.json()["check_run_id"]
    assert second != first
    assert await _run_checks(world, sessions) == 1  # the first is claimed, the second runs
    done = (await _get(world, request_id)).json()
    assert (done["state"], done["last_check_run"]["id"]) == ("needs_correction", second)
    runs = await world.sql(
        "SELECT id, finished_at IS NOT NULL FROM app.publication_check_run ORDER BY started_at"
    )
    assert [(str(r[0]), r[1]) for r in runs] == [(first, True), (second, True)]


async def test_a_replayed_authorize_authorizes_once(world: World):
    await world.page(_text("un"))
    request_id = await _submitted(world)
    headers = _headers("sub-ben", ORG_B) | {"Idempotency-Key": str(new_id())}
    url = f"{BASE}/{request_id}/authorize"
    first = await world.client.post(url, json=DECLARATION, headers=headers)
    replay = await world.client.post(url, json=DECLARATION, headers=headers)
    assert (first.status_code, replay.status_code) == (202, 202)
    assert replay.json() == first.json()
    assert len(await world.sql("SELECT 1 FROM app.publication_authorization")) == 1


async def test_a_worker_with_the_store_and_the_keys_runs_the_rules_on_the_files(
    world: World, sessions: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
):
    # The page of this world is archived by SQL, without a seal: examining it is an `error`, the
    # rules on files never say `passed` (INV-11), and the run still ends (a correctable request).
    monkeypatch.setattr(handlers, "object_store", lambda _: object())
    monkeypatch.setattr(handlers, "key_provider", lambda _: object())
    await world.page(_text("un"), _text(CANARY))
    request_id = await _submitted(world)
    assert (await _authorize(world, request_id)).status_code == 202

    resources = JobResources(sessions, settings=cast(WorkerSettings, object()))
    assert await _run_checks(world, sessions, resources) == 1

    done = (await _get(world, request_id)).json()
    assert done["state"] == "needs_correction"
    by_code = {r["policy_code"]: r for r in done["last_check_run"]["results"]}
    for code in ("integrity.hash", "security.formats", "hidden_metadata.strip"):
        assert by_code[code]["outcome"] == "error", code
    assert CANARY not in str(done)


@pytest.mark.parametrize(
    ("state", "sent"),
    [(RequestState.READY, True), (RequestState.REJECTED, False)],
)
async def test_a_campaign_that_lets_the_request_through_calls_the_publisher_once(
    world: World,
    sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    state: RequestState,
    sent: bool,
):
    # E11.3b1, ADR 0072: `PublicationReady` goes with the move to `ready`, in the same transaction.
    # The rules on files cannot pass here (no tools, INV-11): the decision of the campaign is
    # forced, the way the domain would give it when every blocking rule is `passed`.
    monkeypatch.setattr(campaigns, "next_state", lambda *_: state)
    await world.page(_text("un"))
    request_id = await _submitted(world)
    run_id = (await _authorize(world, request_id)).json()["check_run_id"]

    assert await _run_checks(world, sessions) == 1
    assert await _run_checks(world, sessions) == 0  # a replayed handler sends nothing again

    assert (await _get(world, request_id)).json()["state"] == state.value
    expected = [{"request_id": request_id, "document_id": str(world.document), "run_id": run_id}]
    assert await _ready_events(world) == (expected if sent else [])
