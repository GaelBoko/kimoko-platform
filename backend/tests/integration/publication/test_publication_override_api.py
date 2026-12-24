# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""`POST /publication-check-results/{id}/override`, through the real private application
(E10.4a; INV-11, DOM-07, DB-17, API-04).

Ben is the author (organisation B), Ada another author, Cleo an archivist (not of an institutional
fonds here), Dan the administrator (`+mfa`), Fay an author of organisation C. A campaign is run the
way the worker does, then its results are set by SQL to the case under test.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.publication.test_publication_authorize_api import (
    _authorize,
    _get,
    _post,
    _ready_events,
    _run_checks,
    _submitted,
)
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    CANARY,
    World,
    _text,
    world,
)

pytestmark = pytest.mark.docker

URL = f"{PREFIX}/publication-check-results"
REASON = "Vérifié avec l'auteur le jour même."


async def _checked(world: World, sessions: async_sessionmaker[AsyncSession]) -> str:
    """A request whose campaign has run: `needs_correction` (the tool rules are `skipped`)."""
    await world.page(_text("un"))
    request_id = await _submitted(world)
    assert (await _authorize(world, request_id)).status_code == 202
    await _run_checks(world, sessions)
    assert (await _get(world, request_id)).json()["state"] == "needs_correction"
    return request_id


async def _set(world: World, request_id: str, **outcomes: str) -> None:
    """Every blocking result of the latest campaign becomes `passed`, but those named."""
    run = (await _get(world, request_id)).json()["last_check_run"]["id"]
    await world.sql(
        "UPDATE app.publication_check_result SET outcome = 'passed'"
        " WHERE run_id = $1 AND severity = 'blocking'",
        UUID(run),
    )
    for code, outcome in outcomes.items():
        await world.sql(
            "UPDATE app.publication_check_result SET outcome = $3::app.check_outcome"
            " WHERE run_id = $1 AND policy_code = $2",
            UUID(run), code.replace("__", "."), outcome,
        )  # fmt: skip


async def _result(world: World, request_id: str, code: str) -> str:
    run = (await _get(world, request_id)).json()["last_check_run"]
    return next(str(r["id"]) for r in run["results"] if r["policy_code"] == code)


async def _override(
    world: World,
    result_id: str,
    reason: str = REASON,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    *,
    key: str | None = None,
    body: dict[str, Any] | None = None,
) -> httpx.Response:
    headers = _headers(subject, org) | ({"Idempotency-Key": key or str(new_id())})
    return await world.client.post(
        f"{URL}/{result_id}/override", json=body or {"reason": reason}, headers=headers
    )


async def _state(world: World, request_id: str) -> str:
    return str((await _get(world, request_id)).json()["state"])


async def test_the_author_lifts_the_only_uncertain_result_and_the_request_is_ready(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash="uncertain")
    result = await _result(world, request_id, "integrity.hash")
    assert (await _get(world, request_id)).json()["last_check_run"]["ready"] is False

    lifted = await _override(world, result)

    assert lifted.status_code == 200, lifted.text
    body = lifted.json()
    assert body["id"] == result
    assert body["overridden"] is True
    assert body["overridden_by"] == str(world.people["sub-ben"])
    assert (body["reason"], body["request_state"], body["request_id"]) == (
        REASON,
        "ready",
        request_id,
    )
    seen = (await _get(world, request_id)).json()
    assert seen["state"] == "ready"
    assert seen["last_check_run"]["ready"] is True
    lifted_row = next(r for r in seen["last_check_run"]["results"] if r["id"] == result)
    assert (lifted_row["overridden"], lifted_row["overridable"]) == (True, False)
    assert lifted_row["outcome"] == "uncertain"  # the outcome is kept, the decision is added
    # E11.3b1, ADR 0072: the publisher is called with the campaign the lifting completed.
    assert await _ready_events(world) == [
        {
            "request_id": request_id,
            "document_id": str(world.document),
            "run_id": seen["last_check_run"]["id"],
        }
    ]


async def test_a_remaining_uncertain_result_keeps_the_request_in_needs_correction(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash="uncertain", security__formats="uncertain")
    first = await _result(world, request_id, "integrity.hash")
    second = await _result(world, request_id, "security.formats")

    one = await _override(world, first)
    assert (one.status_code, one.json()["request_state"]) == (200, "needs_correction")
    assert await _state(world, request_id) == "needs_correction"
    assert await _ready_events(world) == []
    two = await _override(world, second)
    assert (two.status_code, two.json()["request_state"]) == (200, "ready")
    assert len(await _ready_events(world)) == 1


async def test_a_failed_result_next_to_the_lifted_one_keeps_the_request_in_needs_correction(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash="uncertain", security__formats="failed")

    lifted = await _override(world, await _result(world, request_id, "integrity.hash"))

    assert (lifted.status_code, lifted.json()["request_state"]) == (200, "needs_correction")
    assert (await _get(world, request_id)).json()["last_check_run"]["ready"] is False
    assert await _ready_events(world) == []


@pytest.mark.parametrize("outcome", ["failed", "error", "skipped", "passed"])
async def test_only_an_uncertain_result_is_lifted(
    world: World, sessions: async_sessionmaker[AsyncSession], outcome: str
):
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash=outcome)

    refused = await _override(world, await _result(world, request_id, "integrity.hash"))

    assert (refused.status_code, refused.json()["code"]) == (409, "CHECK_NOT_OVERRIDABLE")
    assert await _state(world, request_id) == "needs_correction"
    rows = await world.sql(
        "SELECT 1 FROM app.publication_check_result WHERE overridden_by IS NOT NULL"
    )
    assert rows == []


async def test_a_warning_a_lifted_result_and_an_earlier_campaign_are_refused(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash="uncertain", security__formats="uncertain")
    warning = await _result(world, request_id, "quality.legibility")
    await world.sql(
        "UPDATE app.publication_check_result SET outcome = 'uncertain' WHERE id = $1", UUID(warning)
    )
    refused = await _override(world, warning)
    assert (refused.status_code, refused.json()["code"]) == (409, "CHECK_NOT_OVERRIDABLE")

    old = await _result(world, request_id, "integrity.hash")
    assert (await _override(world, old)).status_code == 200
    again = await _override(world, old)
    assert (again.status_code, again.json()["code"]) == (409, "CHECK_NOT_OVERRIDABLE")

    # A new campaign: the results of the first one are not the latest any more.
    assert (await _post(world, request_id, "recheck")).status_code == 202
    await _run_checks(world, sessions)
    assert await _state(world, request_id) == "needs_correction"
    stale = await _override(world, await _first_result(world, request_id, "security.formats"))
    assert (stale.status_code, stale.json()["code"]) == (409, "CHECK_NOT_OVERRIDABLE")


async def _first_result(world: World, request_id: str, code: str) -> str:
    """The result of `code` in the first (oldest) campaign."""
    rows = await world.sql(
        "SELECT res.id FROM app.publication_check_result res"
        " JOIN app.publication_check_run run ON run.id = res.run_id"
        " WHERE run.request_id = $1 AND res.policy_code = $2 ORDER BY run.started_at LIMIT 1",
        UUID(request_id), code,
    )  # fmt: skip
    return str(rows[0][0])


async def test_a_recheck_does_not_carry_the_liftings_over(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash="uncertain", security__formats="uncertain")
    assert (
        await _override(world, await _result(world, request_id, "integrity.hash"))
    ).status_code == 200

    assert (await _post(world, request_id, "recheck")).status_code == 202
    await _run_checks(world, sessions)

    latest = (await _get(world, request_id)).json()["last_check_run"]
    assert all(r["overridden"] is False for r in latest["results"])
    assert latest["ready"] is False


async def test_the_request_must_be_in_needs_correction(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash="uncertain")
    result = await _result(world, request_id, "integrity.hash")
    for state in ("checking", "ready", "cancelled"):
        await world.sql(
            "UPDATE app.publication_request SET state = $2::app.publication_request_state"
            " WHERE id = $1",
            UUID(request_id), state,
        )  # fmt: skip
        refused = await _override(world, result)
        assert (refused.status_code, refused.json()["code"]) == (
            409,
            "PUBLICATION_INVALID_TRANSITION",
        ), state


async def test_who_may_lift(world: World, sessions: async_sessionmaker[AsyncSession]):
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash="uncertain")
    result = await _result(world, request_id, "integrity.hash")

    for subject, org in (("sub-ada", ORG_B), ("sub-fay", ORG_C), ("sub-cleo+mfa", ORG_B)):
        refused = await _override(world, result, subject=subject, org=org)
        assert refused.status_code == 404, subject
    assert (await _override(world, str(new_id()))).status_code == 404
    no_factor = await _override(world, result, subject="sub-dan")
    assert (no_factor.status_code, no_factor.json()["code"]) == (403, "MFA_REQUIRED")
    rows = await world.sql(
        "SELECT 1 FROM app.publication_check_result WHERE overridden_by IS NOT NULL"
    )
    assert rows == []

    assert (await _override(world, result, subject="sub-dan+mfa")).status_code == 200
    who = await world.sql(
        "SELECT overridden_by FROM app.publication_check_result WHERE overridden_by IS NOT NULL"
    )
    assert [r[0] for r in who] == [world.people["sub-dan"]]


async def test_the_reason_is_between_10_and_1000_characters_and_the_key_is_required(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash="uncertain")
    result = await _result(world, request_id, "integrity.hash")

    for reason in ("court", " " * 30, "x" * 1001):
        bad = await _override(world, result, reason)
        assert (bad.status_code, bad.json()["code"]) == (422, "VALIDATION_ERROR"), reason
    extra = await _override(world, result, body={"reason": REASON, "by": "x"})
    assert extra.status_code == 422
    no_key = await world.client.post(
        f"{URL}/{result}/override", json={"reason": REASON}, headers=_headers("sub-ben", ORG_B)
    )
    assert no_key.status_code == 428
    assert (await _override(world, result, "x" * 1000)).status_code == 200


async def test_a_replayed_lifting_lifts_once_and_a_new_key_is_refused(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash="uncertain", security__formats="uncertain")
    result = await _result(world, request_id, "integrity.hash")
    key = str(new_id())

    first = await _override(world, result, key=key)
    replay = await _override(world, result, key=key)

    assert (first.status_code, replay.status_code) == (200, 200)
    assert replay.json() == first.json()
    journal = await world.sql(
        "SELECT 1 FROM app.audit_log WHERE operation = 'PUBLICATION_CHECK_OVERRIDDEN'"
    )
    assert len(journal) == 1
    other = await _override(world, result)
    assert (other.status_code, other.json()["code"]) == (409, "CHECK_NOT_OVERRIDABLE")


async def test_the_reason_never_reaches_the_journal_or_the_outbox(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash="uncertain")
    result = await _result(world, request_id, "integrity.hash")
    reason = f"Vérifié, {CANARY}, avec l'auteur."

    assert (await _override(world, result, reason)).status_code == 200

    for table in ("audit_log", "outbox_event"):
        found = await world.sql(f"SELECT t::text FROM app.{table} t")  # noqa: S608
        assert all(CANARY not in row[0] for row in found), table
    entry = await world.sql(
        "SELECT details::text FROM app.audit_log WHERE operation = 'PUBLICATION_CHECK_OVERRIDDEN'"
    )
    assert len(entry) == 1
    assert f'"reason_length": {len(reason)}' in entry[0][0]
    assert '"policy_code": "integrity.hash"' in entry[0][0]
    assert 'reason":' not in entry[0][0].replace("reason_length", "")


async def test_a_replayed_lifting_that_makes_the_request_ready_calls_the_publisher_once(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    # E11.3b1, ADR 0072: the replay answers from the stored response, no second event.
    request_id = await _checked(world, sessions)
    await _set(world, request_id, integrity__hash="uncertain")
    result = await _result(world, request_id, "integrity.hash")
    key = str(new_id())

    first = await _override(world, result, key=key)
    replay = await _override(world, result, key=key)

    assert (first.json()["request_state"], replay.status_code) == ("ready", 200)
    assert len(await _ready_events(world)) == 1
