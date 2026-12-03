"""`GET /organizations/{org_id}/members` through the real private application
(API_SPECIFICATION.md §6, §8.1; INV-4, INV-5, API-02, SEC-01).

Real PostgreSQL with `app_rw`: the list is read under the RLS of the active organisation.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import create_engine
from kimoko.core.pagination import CursorCodec
from kimoko.main_api import PREFIX, build_app
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity.test_me_api import (
    ORG_B,
    ORG_C,
    _add_organization,
    _grant,
    _headers,
    _revoke,
    _StubVerifier,
    _user_id,
)

pytestmark = pytest.mark.docker

# Canary (CLAUDE.md §11): a member of C whose name must never reach an administrator of B.
CANARY = "sub-canari-e15d-c"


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
    app = build_app(
        engine, verifier=_StubVerifier(), cursors=CursorCodec([secrets.token_bytes(32)])
    )
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
    finally:
        await engine.dispose()


@pytest.fixture
async def org_b(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
) -> dict[str, UUID]:
    """B: an administrator, an author, an archivist, a revoked member; C: the canary."""
    pg = kimoko_postgres_at_head
    users = {s: await _user_id(sessions, s) for s in ("sub-ada", "sub-ben", "sub-cy", "sub-old")}
    await _grant(pg, ORG_B, users["sub-ada"], "org_admin")
    await _grant(pg, ORG_B, users["sub-ben"], "author")
    await _grant(pg, ORG_B, users["sub-cy"], "archivist", "author")
    await _grant(pg, ORG_B, users["sub-old"], "author")
    await _revoke(pg, ORG_B, users["sub-old"])
    await _grant(pg, ORG_C, await _user_id(sessions, CANARY), "org_admin")
    return users


def _members(token: str, org: UUID = ORG_B) -> tuple[str, dict[str, str]]:
    return f"{PREFIX}/organizations/{org}/members", _headers(token, org)


async def test_administrator_lists_the_active_members_with_their_roles(
    client: httpx.AsyncClient, org_b: dict[str, UUID]
):
    url, headers = _members("sub-ada+mfa")
    response = await client.get(url, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["next_cursor"] is None
    assert [(m["email"], m["roles"]) for m in body["items"]] == [
        ("sub-ada@example.org", ["org_admin"]),
        ("sub-ben@example.org", ["author"]),
        ("sub-cy@example.org", ["archivist", "author"]),
    ]
    assert body["items"][0]["user_id"] == str(org_b["sub-ada"])
    assert {"display_name", "joined_at"} <= body["items"][0].keys()
    assert "sub-old" not in str(body)
    assert CANARY not in str(body)


async def test_pages_follow_the_cursor_without_gap_or_repeat(
    client: httpx.AsyncClient, org_b: dict[str, UUID]
):
    url, headers = _members("sub-ada+mfa")
    first = (await client.get(url, headers=headers, params={"limit": 2})).json()
    assert len(first["items"]) == 2
    assert first["next_cursor"]
    second = (
        await client.get(url, headers=headers, params={"limit": 2, "cursor": first["next_cursor"]})
    ).json()
    assert second["next_cursor"] is None
    emails = [m["email"] for m in first["items"] + second["items"]]
    assert emails == ["sub-ada@example.org", "sub-ben@example.org", "sub-cy@example.org"]


async def test_cursor_is_bound_to_its_organization(
    kimoko_postgres_at_head: KimokoPostgres,
    client: httpx.AsyncClient,
    org_b: dict[str, UUID],
):
    await _grant(kimoko_postgres_at_head, ORG_C, org_b["sub-ada"], "org_admin")
    url, headers = _members("sub-ada+mfa")
    cursor = (await client.get(url, headers=headers, params={"limit": 1})).json()["next_cursor"]
    other_url, other_headers = _members("sub-ada+mfa", ORG_C)
    replayed = await client.get(other_url, headers=other_headers, params={"cursor": cursor})
    assert replayed.status_code == 400
    assert replayed.json()["code"] == "INVALID_CURSOR"
    forged = await client.get(url, headers=headers, params={"cursor": cursor[:-2] + "AA"})
    assert forged.json()["code"] == "INVALID_CURSOR"


async def test_limit_is_checked(client: httpx.AsyncClient, org_b: dict[str, UUID]):
    url, headers = _members("sub-ada+mfa")
    for limit in (0, 201):
        response = await client.get(url, headers=headers, params={"limit": limit})
        assert response.status_code == 422


async def test_administrator_without_second_factor_is_asked_for_it(
    client: httpx.AsyncClient, org_b: dict[str, UUID]
):
    url, headers = _members("sub-ada")
    response = await client.get(url, headers=headers)
    assert response.status_code == 403
    assert response.json()["code"] == "MFA_REQUIRED"


@pytest.mark.parametrize("token", ["sub-ben", "sub-cy+mfa"])
async def test_members_without_the_permission_are_refused(
    client: httpx.AsyncClient, org_b: dict[str, UUID], token: str
):
    url, headers = _members(token)
    response = await client.get(url, headers=headers)
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN_ACTION"


async def test_another_organization_is_not_found(client: httpx.AsyncClient, org_b: dict[str, UUID]):
    # INV-5, API-02: the administrator of B asks for C, by the path or by the header.
    by_path = await client.get(
        f"{PREFIX}/organizations/{ORG_C}/members", headers=_headers("sub-ada+mfa", ORG_B)
    )
    by_header = await client.get(
        f"{PREFIX}/organizations/{ORG_C}/members", headers=_headers("sub-ada+mfa", ORG_C)
    )
    assert by_path.status_code == by_header.status_code == 404
    assert CANARY not in by_path.text + by_header.text


async def test_a_revoked_administrator_is_not_found(
    kimoko_postgres_at_head: KimokoPostgres,
    client: httpx.AsyncClient,
    org_b: dict[str, UUID],
):
    await _revoke(kimoko_postgres_at_head, ORG_B, org_b["sub-ada"])
    url, headers = _members("sub-ada+mfa")
    assert (await client.get(url, headers=headers)).status_code == 404
