"""`POST /audit:verify`, `POST /platform/audit:verify` and their reports (E2.2b; INV-5, INV-6).

Real private application, role `app_rw`. The request answers 202 with a `pending` report and its
`Location`; the handler `admin.on_audit_verification_requested`, run here as the worker would
(`core.handlers.run_handler`), completes it once. Rights: org_admin on the organisation's chain,
platform_operator on `platform` (second factor required, SEC-01); any other report is `404`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditOperation
from kimoko.core.db import create_engine
from kimoko.core.handlers import run_handler
from kimoko.main_api import PREFIX, build_app
from kimoko.modules.admin.events import AuditVerificationRequested
from kimoko.modules.admin.handlers import on_audit_verification_requested
from tests.fixtures.audit import journal, operations
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity.test_me_api import (
    ORG_B,
    ORG_C,
    _add_organization,
    _grant,
    _headers,
    _platform_role,
    _StubVerifier,
    _user_id,
)

pytestmark = pytest.mark.docker

HANDLER = "admin.on_audit_verification_requested"
VERIFIED = AuditOperation.AUDIT_CHAIN_VERIFIED.value


@pytest.fixture
async def client(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    main_org: UUID,
) -> AsyncIterator[httpx.AsyncClient]:
    pg = kimoko_postgres_at_head
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=2,
    )
    await _add_organization(pg, ORG_B, "org-b", "{}")
    await _add_organization(pg, ORG_C, "org-c", "{}")
    transport = httpx.ASGITransport(app=build_app(engine, verifier=_StubVerifier()))
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
    finally:
        await engine.dispose()


@pytest.fixture
async def people(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
) -> dict[str, UUID]:
    """B: an administrator and an author; C: an administrator; two platform roles."""
    pg = kimoko_postgres_at_head
    subjects = ("sub-ada", "sub-ben", "sub-cy", "sub-op", "sub-sup")
    users = {s: await _user_id(sessions, s) for s in subjects}
    await _grant(pg, ORG_B, users["sub-ada"], "org_admin")
    await _grant(pg, ORG_B, users["sub-ben"], "author")
    await _grant(pg, ORG_C, users["sub-cy"], "org_admin")
    await _platform_role(pg, users["sub-op"], "platform_operator")
    await _platform_role(pg, users["sub-sup"], "central_supervisor")
    return users


async def _requested_event(pg: KimokoPostgres, verification_id: str) -> tuple[str, UUID | None]:
    conn = await owner_connection(pg)
    try:
        row = await conn.fetchrow(
            "SELECT id, organization_id FROM app.outbox_event"
            " WHERE event_type = 'AuditVerificationRequested' AND aggregate_id = $1",
            UUID(verification_id),
        )
    finally:
        await conn.close()
    assert row is not None
    return str(row["id"]), row["organization_id"]


async def _handle(
    pg: KimokoPostgres, sessions: async_sessionmaker[AsyncSession], verification_id: str
) -> bool:
    event_id, organization_id = await _requested_event(pg, verification_id)
    return await run_handler(
        sessions,
        handler=HANDLER,
        event=AuditVerificationRequested,
        body=on_audit_verification_requested,
        event_id=event_id,
        event_type=AuditVerificationRequested.event_type,
        organization_id=None if organization_id is None else str(organization_id),
    )


# --- Organisation chain ----------------------------------------------------------------------


async def test_an_administrator_requests_a_verification_and_reads_its_report(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
):
    pg = kimoko_postgres_at_head
    headers = _headers("sub-ada+mfa", ORG_B)
    response = await client.post(f"{PREFIX}/audit:verify", headers=headers)

    assert response.status_code == 202
    body = response.json()
    assert response.headers["location"] == f"{PREFIX}/audit/verifications/{body['id']}"
    assert (body["chain"], body["kind"], body["state"]) == ("organization", "on_demand", "pending")
    assert body["requested_by"] == str(people["sub-ada"])
    assert body["result"] is None
    assert body["completed_at"] is None
    pending = await client.get(response.headers["location"], headers=headers)
    assert (pending.status_code, pending.json()["state"]) == (200, "pending")
    _, organization_id = await _requested_event(pg, body["id"])
    assert organization_id == ORG_B

    assert await _handle(pg, sessions, body["id"]) is True
    report = (await client.get(response.headers["location"], headers=headers)).json()
    assert (report["state"], report["result"]) == ("completed", "valid")
    assert report["broken_seq"] is None
    assert report["reason"] is None
    entries = await journal(pg, ORG_B)
    assert entries[-1].operation == VERIFIED
    assert entries[-1].details["verification_id"] == body["id"]
    assert entries[-1].details["entries_checked"] == report["entries_checked"]

    # Replayed (dead worker, retried job): no second verification, no second entry.
    assert await _handle(pg, sessions, body["id"]) is False
    assert operations(await journal(pg, ORG_B)).count(VERIFIED) == 1


async def test_only_an_administrator_with_second_factor_may_verify(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    url = f"{PREFIX}/audit:verify"
    without_mfa = await client.post(url, headers=_headers("sub-ada", ORG_B))
    assert (without_mfa.status_code, without_mfa.json()["code"]) == (403, "MFA_REQUIRED")
    author = await client.post(url, headers=_headers("sub-ben+mfa", ORG_B))
    assert (author.status_code, author.json()["code"]) == (403, "FORBIDDEN_ACTION")
    report = f"{PREFIX}/audit/verifications/0193a1b2-0000-7000-8000-00000000dead"
    read = await client.get(report, headers=_headers("sub-ben+mfa", ORG_B))
    assert (read.status_code, read.json()["code"]) == (403, "FORBIDDEN_ACTION")
    missing = await client.post(url, headers=_headers("sub-ada+mfa"))
    assert (missing.status_code, missing.json()["code"]) == (400, "ORGANIZATION_REQUIRED")


async def test_a_report_is_not_found_outside_its_chain(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    created = await client.post(f"{PREFIX}/audit:verify", headers=_headers("sub-ada+mfa", ORG_B))
    location = created.headers["location"]
    verification_id = created.json()["id"]

    other_org = await client.get(location, headers=_headers("sub-cy+mfa", ORG_C))
    assert (other_org.status_code, other_org.json()["code"]) == (404, "NOT_FOUND")
    assert not {"state", "result", "requested_by"} & other_org.json().keys()
    platform = await client.get(
        f"{PREFIX}/platform/audit/verifications/{verification_id}",
        headers=_headers("sub-op+mfa"),
    )
    assert (platform.status_code, platform.json()["code"]) == (404, "NOT_FOUND")
    # A member of B only: C's header is an unknown organisation for them (INV-5).
    foreign = await client.post(f"{PREFIX}/audit:verify", headers=_headers("sub-ada+mfa", ORG_C))
    assert foreign.status_code == 404


# --- Platform chain --------------------------------------------------------------------------


async def test_the_platform_operator_verifies_the_platform_chain(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
):
    pg = kimoko_postgres_at_head
    headers = _headers("sub-op+mfa")
    response = await client.post(f"{PREFIX}/platform/audit:verify", headers=headers)

    assert response.status_code == 202
    body = response.json()
    location = f"{PREFIX}/platform/audit/verifications/{body['id']}"
    assert response.headers["location"] == location
    assert (body["chain"], body["state"], body["requested_by"]) == (
        "platform",
        "pending",
        str(people["sub-op"]),
    )
    _, organization_id = await _requested_event(pg, body["id"])
    assert organization_id is None

    assert await _handle(pg, sessions, body["id"]) is True
    report = (await client.get(location, headers=headers)).json()
    assert (report["state"], report["result"]) == ("completed", "valid")
    assert (await journal(pg, None))[-1].details["verification_id"] == body["id"]
    # The organisation context never reaches the platform report (DB-04).
    org_view = await client.get(
        f"{PREFIX}/audit/verifications/{body['id']}", headers=_headers("sub-ada+mfa", ORG_B)
    )
    assert org_view.status_code == 404


async def test_the_platform_routes_refuse_the_organisation_header_and_other_roles(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    url = f"{PREFIX}/platform/audit:verify"
    with_header = await client.post(url, headers=_headers("sub-op+mfa", ORG_B))
    assert (with_header.status_code, with_header.json()["code"]) == (422, "VALIDATION_ERROR")
    assert with_header.json()["errors"][0]["field"] == "X-Organization-Id"
    without_mfa = await client.post(url, headers=_headers("sub-op"))
    assert (without_mfa.status_code, without_mfa.json()["code"]) == (403, "MFA_REQUIRED")
    for subject in ("sub-sup+mfa", "sub-ada+mfa"):  # supervisor; org_admin without platform role
        refused = await client.post(url, headers=_headers(subject))
        assert (refused.status_code, refused.json()["code"]) == (403, "FORBIDDEN_ACTION")
    anonymous = await client.post(url)
    assert anonymous.status_code == 401


# --- Idempotency-Key (E2.5) ------------------------------------------------------------------


async def _requested_events(pg: KimokoPostgres) -> int:
    conn = await owner_connection(pg)
    try:
        return int(
            await conn.fetchval(
                "SELECT count(*) FROM app.outbox_event"
                " WHERE event_type = 'AuditVerificationRequested'"
            )
        )
    finally:
        await conn.close()


async def test_a_request_replayed_with_its_key_creates_one_report(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    headers = {**_headers("sub-ada+mfa", ORG_B), "Idempotency-Key": "0193a1b2-verify-once"}
    first = await client.post(f"{PREFIX}/audit:verify", headers=headers)
    again = await client.post(f"{PREFIX}/audit:verify", headers=headers)

    assert first.status_code == again.status_code == 202
    assert first.json() == again.json()
    assert first.headers["location"] == again.headers["location"]
    assert await _requested_events(kimoko_postgres_at_head) == 1

    other_body = await client.post(f"{PREFIX}/audit:verify", headers=headers, json={})
    assert (other_body.status_code, other_body.json()["code"]) == (409, "IDEMPOTENCY_KEY_REUSED")
    without_key = await client.post(
        f"{PREFIX}/audit:verify", headers=_headers("sub-ada+mfa", ORG_B)
    )
    assert without_key.status_code == 202  # accepted, not mandatory here (§5.1)
    assert await _requested_events(kimoko_postgres_at_head) == 2


async def test_a_refused_request_stores_nothing_under_its_key(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    headers = {**_headers("sub-ben+mfa", ORG_B), "Idempotency-Key": "0193a1b2-refused"}
    refused = await client.post(f"{PREFIX}/audit:verify", headers=headers)
    assert (refused.status_code, refused.json()["code"]) == (403, "FORBIDDEN_ACTION")
    again = await client.post(f"{PREFIX}/audit:verify", headers=headers)
    assert (again.status_code, again.json()["code"]) == (403, "FORBIDDEN_ACTION")
