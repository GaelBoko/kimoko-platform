"""`GET /audit` (E13.1a; INV-4, INV-5, INV-6, SEC-01, ADR 0099).

Real private application, role `app_rw`, entries written by `AuditLog`. The administrator reads
the journal of the active organisation (filters, period, cursor by `seq`); every other role is
refused, another organisation is `404`, and reading writes nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.clock import FrozenClock, use_clock
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.main_api import PREFIX
from tests.fixtures.audit import journal
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.admin import test_audit_verify_api as base
from tests.integration.admin import test_fixity_reports_api as fixity
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _grant, _headers, _user_id

pytestmark = pytest.mark.docker

client = fixity.client
people = base.people
URL = f"{PREFIX}/audit"
START = datetime(2027, 3, 1, 8, 0, tzinfo=UTC)
PAGE = ids.new_id()
Sessions = async_sessionmaker[AsyncSession]


async def _write(sessions: Sessions, org: UUID, actor: AuditActor, *codes: str) -> None:
    """Three entries an hour apart, from `START`: a document, a page, then a system check."""
    clock = FrozenClock(START)
    entries = (
        (actor, AuditOperation.DOCUMENT_CREATED, "document", ids.new_id()),
        (actor, AuditOperation.PAGE_ARCHIVED, "page", PAGE),
        (AuditActor.system_actor("system:test"), AuditOperation.FIXITY_CHECKED, "page", PAGE),
    )
    with use_clock(clock):
        for (who, operation, kind, target), code in zip(entries, codes, strict=True):
            async with UnitOfWork(sessions, DbScope.for_organization(org)) as uow:
                await AuditLog().append(uow, who, operation, kind, target, {"code": code})
            clock.advance(timedelta(hours=1))


@pytest.fixture
async def written(sessions: Sessions, people: dict[str, UUID]) -> dict[str, UUID]:
    ada = AuditActor.user(people["sub-ada"], ["org_admin"])
    await _write(sessions, ORG_B, ada, "b1", "b2", "b3")
    cy = AuditActor.user(people["sub-cy"], ["org_admin"])
    await _write(sessions, ORG_C, cy, "canary-c1", "canary-c2", "canary-c3")
    return people


async def _codes(client: httpx.AsyncClient, **params: str) -> list[object]:
    response = await client.get(URL, headers=_headers("sub-ada+mfa", ORG_B), params=params)
    assert response.status_code == 200, response.text
    return [item["details"].get("code") for item in response.json()["items"]]


async def test_the_administrator_reads_the_entries_newest_first(
    client: httpx.AsyncClient, written: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    before = await journal(kimoko_postgres_at_head, ORG_B)
    response = await client.get(URL, headers=_headers("sub-ada+mfa", ORG_B))
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"items", "next_cursor"}  # no total
    assert [i["seq"] for i in body["items"]] == [e.seq for e in reversed(before)]
    system, archived = body["items"][:2]
    assert (system["actor_id"], system["actor_system"]) == (None, "system:test")
    assert archived == {
        "id": archived["id"],
        "seq": archived["seq"],
        "occurred_at": "2027-03-01T09:00:00Z",
        "operation": "PAGE_ARCHIVED",
        "object_type": "page",
        "object_id": str(PAGE),
        "actor_id": str(written["sub-ada"]),
        "actor_role": "org_admin",
        "actor_system": None,
        "details": {"code": "b2"},
    }
    assert await journal(kimoko_postgres_at_head, ORG_B) == before  # reading writes nothing


async def test_filters_restrict_the_entries(client: httpx.AsyncClient, written: dict[str, UUID]):
    assert await _codes(client, object_type="document") == ["b1"]
    assert await _codes(client, object_id=str(PAGE)) == ["b3", "b2"]
    assert await _codes(client, operation="PAGE_ARCHIVED") == ["b2"]
    assert await _codes(client, operation="NO_SUCH_OPERATION") == []
    assert await _codes(client, actor_id=str(written["sub-ada"])) == ["b2", "b1"]
    assert await _codes(client, actor_id=str(written["sub-cy"])) == []
    # `from` included, `to` excluded.
    period = {"from": "2027-03-01T09:00:00Z", "to": "2027-03-01T10:00:00Z"}
    assert await _codes(client, **period) == ["b2"]


async def test_the_cursor_walks_the_journal_and_is_bound_to_its_filters(
    client: httpx.AsyncClient, written: dict[str, UUID]
):
    headers = _headers("sub-ada+mfa", ORG_B)
    params = {"object_id": str(PAGE), "limit": "1"}
    first = (await client.get(URL, headers=headers, params=params)).json()
    cursor = first["next_cursor"]
    second = (await client.get(URL, headers=headers, params=params | {"cursor": cursor})).json()
    assert [i["details"]["code"] for i in first["items"] + second["items"]] == ["b3", "b2"]
    assert second["next_cursor"] is None

    for who, org, query in (
        ("sub-ada+mfa", ORG_B, {"cursor": cursor}),  # other filters
        ("sub-cy+mfa", ORG_C, params | {"cursor": cursor}),  # other organisation
    ):
        refused = await client.get(URL, headers=_headers(who, org), params=query)
        assert (refused.status_code, refused.json()["code"]) == (400, "INVALID_CURSOR")


@pytest.mark.parametrize(
    "params",
    [
        {"from": "2027-03-01T09:00:00"},  # no time zone
        {"operation": "page archived"},
        {"object_type": "Page"},
        {"object_id": "1"},
        {"limit": "201"},
    ],
)
async def test_invalid_filters_are_refused(
    client: httpx.AsyncClient, people: dict[str, UUID], params: dict[str, str]
):
    response = await client.get(URL, headers=_headers("sub-ada+mfa", ORG_B), params=params)
    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_ERROR")


async def test_every_other_role_is_refused(
    client: httpx.AsyncClient,
    written: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: Sessions,
):
    ari = await _user_id(sessions, "sub-ari")
    await _grant(kimoko_postgres_at_head, ORG_B, ari, "archivist")
    for who, code in (
        ("sub-ben", "FORBIDDEN_ACTION"),  # author
        ("sub-ada", "MFA_REQUIRED"),  # administrator without second factor
    ):
        response = await client.get(URL, headers=_headers(who, ORG_B))
        assert (response.status_code, response.json()["code"]) == (403, code), who
    # the archivist follows the matrix (ADR 0099): reads with the second factor, not without
    allowed = await client.get(URL, headers=_headers("sub-ari+mfa", ORG_B))
    assert allowed.status_code == 200
    no_factor = await client.get(URL, headers=_headers("sub-ari", ORG_B))
    assert (no_factor.status_code, no_factor.json()["code"]) == (403, "MFA_REQUIRED")


async def test_another_organisation_and_the_platform_roles_reach_nothing(
    client: httpx.AsyncClient, written: dict[str, UUID]
):
    own = await client.get(URL, headers=_headers("sub-ada+mfa", ORG_B))
    assert "canary-c" not in own.text
    for who in ("sub-cy+mfa", "sub-sup+mfa", "sub-op+mfa"):
        response = await client.get(URL, headers=_headers(who, ORG_B))
        assert response.status_code == 404, who
