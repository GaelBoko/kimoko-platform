# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""`GET` and `PUT /admin/publication-policies`, through the real private application
(E10.4b; API-12, INV-11, DB-17, ADR 0065).

Dan is the administrator of organisation B (`+mfa`: with a second factor), Ben and Ada authors,
Cleo an archivist, Fay an author of organisation C.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import UnitOfWork
from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from kimoko.modules.publication.repositories.policies import read_active_policies
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.publication.test_publication_authorize_api import (
    _authorize,
    _get,
    _post,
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

URL = f"{PREFIX}/admin/publication-policies"
PHONE_TEXT = "Appelez-moi au 01 23 45 67 89 demain."  # a telephone number: confidence 0.6
BLOCKING = {
    "integrity.archived",
    "integrity.hash",
    "scope.exact",
    "security.antivirus",
    "security.formats",
    "privacy.pii",
    "hidden_metadata.strip",
    "identification.org_rights",
    "consent.required",
    "consent.sacred",
    "consent.living_person_sheet",
}


async def _list(world: World, subject: str = "sub-dan+mfa", org: UUID = ORG_B) -> httpx.Response:
    return await world.client.get(URL, headers=_headers(subject, org))


async def _put(
    world: World,
    code: str,
    body: dict[str, Any] | None = None,
    subject: str = "sub-dan+mfa",
    org: UUID = ORG_B,
    *,
    key: str | None = None,
) -> httpx.Response:
    headers = _headers(subject, org) | {"Idempotency-Key": key or str(new_id())}
    return await world.client.put(f"{URL}/{code}", json=body or {}, headers=headers)


async def _org_rows(world: World, code: str) -> list[tuple[int, str, bool]]:
    rows = await world.sql(
        "SELECT version, parameters::text, is_active FROM app.publication_policy"
        " WHERE organization_id = $1 AND code = $2 ORDER BY version",
        ORG_B,
        code,
    )
    return [(r[0], r[1], r[2]) for r in rows]


async def test_only_the_administrator_with_a_second_factor_manages_the_rules(world: World):
    no_factor = await _list(world, "sub-dan")
    assert (no_factor.status_code, no_factor.json()["code"]) == (403, "MFA_REQUIRED")
    put_no_factor = await _put(world, "privacy.pii", {"parameters": {}}, "sub-dan")
    assert (put_no_factor.status_code, put_no_factor.json()["code"]) == (403, "MFA_REQUIRED")

    for subject, org in (("sub-ben", ORG_B), ("sub-ada", ORG_B), ("sub-cleo+mfa", ORG_B)):
        assert (await _list(world, subject, org)).status_code == 403, subject
        refused = await _put(world, "privacy.pii", {"parameters": {}}, subject, org)
        assert refused.status_code == 403, subject
    other_org = await _list(world, "sub-fay", ORG_C)  # an author of another organisation
    assert other_org.status_code == 403
    assert await _org_rows(world, "privacy.pii") == []

    assert (await _list(world)).status_code == 200


async def test_the_list_shows_the_fourteen_global_rules_then_the_version_of_the_organisation(
    world: World,
):
    first = (await _list(world)).json()["items"]

    assert len(first) == 14
    assert {r["source"] for r in first} == {"global"}
    assert {(r["version"], r["global_version"]) for r in first} == {(1, 1)}
    by_code = {r["code"]: r for r in first}
    assert {c for c, r in by_code.items() if r["severity"] == "blocking"} == BLOCKING
    assert by_code["consent.living_person_sheet"]["is_active"] is False  # DB-27
    assert by_code["consent.sacred"]["rejects_definitively"] is True
    # Only a rule that does not block, and is on, can be switched off.
    assert {c for c, r in by_code.items() if r["can_disable"]} == {
        "privacy.signatures",
        "quality.legibility",
        "sources.unsourced",
    }

    put = await _put(world, "privacy.pii", {"parameters": {"high_confidence": 0.9}})
    assert put.status_code == 200, put.text

    after = {r["code"]: r for r in (await _list(world)).json()["items"]}
    assert after["privacy.pii"]["source"] == "organization"
    assert after["privacy.pii"]["parameters"] == {"high_confidence": 0.9}
    assert after["privacy.pii"]["version"] == 1
    assert {c for c, r in after.items() if r["source"] == "global"} == set(after) - {"privacy.pii"}


async def test_each_put_is_a_new_version_the_parameters_replace_the_former_and_nothing_is_updated(
    world: World,
):
    one = await _put(world, "privacy.pii", {"parameters": {"high_confidence": 0.9}})
    assert one.status_code == 200
    assert (one.json()["source"], one.json()["version"]) == ("organization", 1)
    assert one.json()["global_version"] == 1

    two = await _put(world, "privacy.pii", {"parameters": {}})

    assert (two.status_code, two.json()["version"], two.json()["parameters"]) == (200, 2, {})
    rows = await _org_rows(world, "privacy.pii")
    assert rows == [(1, '{"high_confidence": 0.9}', True), (2, "{}", True)]  # the first one stays
    globals_ = await world.sql(
        "SELECT version FROM app.publication_policy WHERE organization_id IS NULL"
    )
    assert [r[0] for r in globals_] == [1] * 14  # the global rules are never touched


async def test_a_rule_that_does_not_block_can_be_switched_off_and_stays_so_until_said(
    world: World,
):
    off = await _put(world, "privacy.signatures", {"is_active": False})
    assert (off.status_code, off.json()["is_active"], off.json()["can_disable"]) == (
        200,
        False,
        False,
    )

    again = await _put(world, "privacy.signatures", {"parameters": {}})  # `is_active` unchanged
    assert (again.json()["version"], again.json()["is_active"]) == (2, False)
    back = await _put(world, "privacy.signatures", {"is_active": True})
    assert (back.json()["version"], back.json()["is_active"]) == (3, True)
    assert [r[2] for r in await _org_rows(world, "privacy.signatures")] == [False, False, True]


async def test_the_organisation_cannot_weaken_a_rule(world: World):
    for code, body in (
        ("integrity.hash", {"is_active": False}),  # a blocking rule
        ("consent.sacred", {"is_active": False}),
        ("consent.living_person_sheet", {"is_active": True}),  # off in phase 1
    ):
        refused = await _put(world, code, body)
        assert (refused.status_code, refused.json()["code"]) == (409, "POLICY_NOT_WEAKENABLE"), code
        assert await _org_rows(world, code) == [], code

    # There is no way to send a severity: the body is closed.
    weaker = await _put(world, "integrity.hash", {"severity": "info"})
    assert (weaker.status_code, weaker.json()["code"]) == (422, "VALIDATION_ERROR")
    # Staying as it is is fine, even for a rule that is off.
    kept = await _put(world, "consent.living_person_sheet", {"is_active": False})
    assert (kept.status_code, kept.json()["is_active"]) == (200, False)


@pytest.mark.parametrize(
    ("code", "parameters"),
    [
        ("privacy.pii", {"high_confidence": 1.5}),
        ("privacy.pii", {"high_confidence": -0.1}),
        ("privacy.pii", {"high_confidence": "0.5"}),
        ("privacy.pii", {"high_confidence": True}),
        ("privacy.pii", {"unknown": 0.5}),
        ("privacy.pii", {"min_quality_score": 0.5}),  # another rule's parameter
        ("integrity.hash", {"anything": 1}),  # a rule that reads none
    ],
)
async def test_a_parameter_the_rule_does_not_read_or_out_of_range_is_refused(
    world: World, code: str, parameters: dict[str, Any]
):
    refused = await _put(world, code, {"parameters": parameters})

    assert (refused.status_code, refused.json()["code"]) == (422, "VALIDATION_ERROR")
    assert await _org_rows(world, code) == []


async def test_an_unknown_rule_is_a_404(world: World):
    refused = await _put(world, "no.such_rule", {"parameters": {}})
    assert (refused.status_code, refused.json()["code"]) == (404, "NOT_FOUND")


async def test_a_replayed_put_writes_one_version_and_a_new_key_the_next(world: World):
    key = str(new_id())
    body = {"parameters": {"high_confidence": 0.9}}

    first = await _put(world, "privacy.pii", body, key=key)
    replay = await _put(world, "privacy.pii", body, key=key)

    assert (first.status_code, replay.status_code) == (200, 200)
    assert replay.json() == first.json()
    assert len(await _org_rows(world, "privacy.pii")) == 1
    assert (await _put(world, "privacy.pii", body)).json()["version"] == 2


async def test_a_threshold_of_the_organisation_changes_its_campaigns_and_no_other(
    world: World, sessions: async_sessionmaker[AsyncSession]
):
    await world.page(_text(PHONE_TEXT))
    request_id = await _submitted(world)
    assert (await _authorize(world, request_id)).status_code == 202
    await _run_checks(world, sessions)

    def pii(body: dict[str, Any]) -> dict[str, Any]:
        run = body["last_check_run"]
        return next(r for r in run["results"] if r["policy_code"] == "privacy.pii")

    before = pii((await _get(world, request_id)).json())
    # A telephone number is a medium-confidence detection: a person decides (`uncertain`).
    assert (before["outcome"], before["policy_version"]) == ("uncertain", 1)

    assert (
        await _put(world, "privacy.pii", {"parameters": {"high_confidence": 0.5}})
    ).status_code == 200
    assert (await _post(world, request_id, "recheck")).status_code == 202
    await _run_checks(world, sessions)

    after = pii((await _get(world, request_id)).json())
    assert after["outcome"] == "failed"  # 0.6 is now high confidence
    rows = await world.sql(
        "SELECT p.organization_id, res.policy_version FROM app.publication_check_result res"
        " JOIN app.publication_policy p ON p.id = res.policy_id"
        " WHERE res.policy_code = 'privacy.pii' ORDER BY res.policy_version, p.organization_id"
    )
    # The first campaign ran the global rule, the second the version of the organisation.
    assert {(r[0], r[1]) for r in rows} == {(None, 1), (ORG_B, 1)}

    # Another organisation keeps the global rule and its default threshold.
    context = world.policy("sub-fay", "author", ORG_C).context
    async with UnitOfWork(sessions, context.db_scope()) as uow:
        theirs = await read_active_policies(uow.session, ORG_C)
    assert len(theirs) == 13  # the rule of phase 2 is off
    assert next(p for p in theirs if p.code == "privacy.pii").parameters == {}


async def test_the_journal_names_the_parameters_never_their_values(world: World):
    response = await _put(world, "privacy.pii", {"parameters": {"high_confidence": 0.31337}})
    assert response.status_code == 200

    entry = await world.sql(
        "SELECT details::text, object_type FROM app.audit_log WHERE operation = 'POLICY_UPDATED'"
    )
    assert len(entry) == 1
    assert entry[0][1] == "publication_policy"
    details = entry[0][0]
    assert '"parameter_keys": "high_confidence"' in details
    assert '"scope": "organization"' in details
    assert '"code": "privacy.pii"' in details
    assert '"version": 1' in details
    for table in ("audit_log", "outbox_event"):
        found = await world.sql(f"SELECT t::text FROM app.{table} t")  # noqa: S608
        assert all("0.31337" not in row[0] for row in found), table
    assert not any(
        CANARY in row[0] for row in await world.sql("SELECT t::text FROM app.audit_log t")
    )
