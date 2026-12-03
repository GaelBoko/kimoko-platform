"""Members of the organisation through the real private application: list, roles, removal
(API_SPECIFICATION.md §6, §8.1; INV-4, INV-5, API-02, API-05, SEC-01, DEP-14, H-30).

Real PostgreSQL with `app_rw`: the list is read under the RLS of the active organisation.
"""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import AsyncIterator
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import create_engine
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.pagination import CursorCodec
from kimoko.main_api import PREFIX, build_app
from tests.fixtures.audit import journal
from tests.fixtures.keycloak import InMemoryIdentityProvider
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
    identity_provider: InMemoryIdentityProvider,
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
        engine,
        verifier=_StubVerifier(),
        cursors=CursorCodec([secrets.token_bytes(32)]),
        identity_provider=identity_provider,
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


# --- PUT /organizations/{org_id}/members/{user_id}/roles -------------------------------------


def _roles_url(org: UUID, user: UUID) -> str:
    return f"{PREFIX}/organizations/{org}/members/{user}/roles"


async def test_administrator_replaces_the_roles_of_a_member(
    kimoko_postgres_at_head: KimokoPostgres,
    client: httpx.AsyncClient,
    org_b: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    ben = org_b["sub-ben"]
    response = await client.put(
        _roles_url(ORG_B, ben),
        headers=_headers("sub-ada+mfa", ORG_B),
        json={"roles": ["archivist", "author", "author"]},
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["user_id"], body["roles"]) == (str(ben), ["archivist", "author"])
    # DEP-14: a sensitive role puts the account in the group that asks for the second factor.
    assert identity_provider.mfa_required == {"sub-ben"}

    demoted = await client.put(
        _roles_url(ORG_B, ben), headers=_headers("sub-ada+mfa", ORG_B), json={"roles": []}
    )
    assert demoted.json()["roles"] == []
    # H-30: never taken out of the group automatically.
    assert identity_provider.mfa_required == {"sub-ben"}
    # INV-6: one entry per role, by the administrator, on the membership.
    entries = await journal(kimoko_postgres_at_head, ORG_B)
    assert [(e.operation, e.details) for e in entries] == [
        ("ROLE_GRANTED", {"user_id": str(ben), "role": "archivist"}),
        ("ROLE_REVOKED", {"user_id": str(ben), "role": "archivist"}),
        ("ROLE_REVOKED", {"user_id": str(ben), "role": "author"}),
    ]
    assert {(e.actor_id, e.actor_role) for e in entries} == {(org_b["sub-ada"], "org_admin")}
    assert len({e.object_id for e in entries}) == 1


async def test_a_non_sensitive_role_does_not_touch_the_group(
    client: httpx.AsyncClient,
    org_b: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    response = await client.put(
        _roles_url(ORG_B, org_b["sub-cy"]),
        headers=_headers("sub-ada+mfa", ORG_B),
        json={"roles": ["author"]},
    )
    assert response.json()["roles"] == ["author"]
    assert identity_provider.mfa_required == set()


@pytest.mark.parametrize(
    "roles", [["validator"], ["platform_operator"], ["guest_contributor"], ["visitor"], ["x"]]
)
async def test_roles_that_cannot_be_held_here_are_refused(
    client: httpx.AsyncClient, org_b: dict[str, UUID], roles: list[str]
):
    response = await client.put(
        _roles_url(ORG_B, org_b["sub-ben"]),
        headers=_headers("sub-ada+mfa", ORG_B),
        json={"roles": roles},
    )
    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "roles"


async def test_the_last_administrator_keeps_the_role(
    kimoko_postgres_at_head: KimokoPostgres, client: httpx.AsyncClient, org_b: dict[str, UUID]
):
    ada = org_b["sub-ada"]
    response = await client.put(
        _roles_url(ORG_B, ada), headers=_headers("sub-ada+mfa", ORG_B), json={"roles": ["author"]}
    )
    assert response.status_code == 409
    assert response.json()["code"] == "LAST_ORG_ADMIN"
    assert await journal(kimoko_postgres_at_head, ORG_B) == []  # a refusal journals nothing
    # Once a second administrator exists, the first one may step down.
    await client.put(
        _roles_url(ORG_B, org_b["sub-ben"]),
        headers=_headers("sub-ada+mfa", ORG_B),
        json={"roles": ["org_admin"]},
    )
    stepped_down = await client.put(
        _roles_url(ORG_B, ada), headers=_headers("sub-ada+mfa", ORG_B), json={"roles": ["author"]}
    )
    assert stepped_down.status_code == 200


async def test_nothing_is_written_when_the_identity_provider_fails(
    client: httpx.AsyncClient,
    org_b: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
    monkeypatch: pytest.MonkeyPatch,
):
    async def unavailable(subject: str, *, required: bool) -> None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)

    monkeypatch.setattr(identity_provider, "require_second_factor", unavailable)
    url, headers = _members("sub-ada+mfa")
    response = await client.put(
        _roles_url(ORG_B, org_b["sub-ben"]), headers=headers, json={"roles": ["org_admin"]}
    )
    assert response.status_code == 503
    roles = {
        m["email"]: m["roles"] for m in (await client.get(url, headers=headers)).json()["items"]
    }
    assert roles["sub-ben@example.org"] == ["author"]


async def test_role_changes_are_checked_like_the_list(
    client: httpx.AsyncClient, org_b: dict[str, UUID]
):
    ben, body = org_b["sub-ben"], {"roles": ["org_admin"]}
    no_mfa = await client.put(_roles_url(ORG_B, ben), headers=_headers("sub-ada", ORG_B), json=body)
    assert no_mfa.json()["code"] == "MFA_REQUIRED"
    author = await client.put(_roles_url(ORG_B, ben), headers=_headers("sub-ben", ORG_B), json=body)
    assert author.json()["code"] == "FORBIDDEN_ACTION"
    # Another organisation, a revoked member, an unknown user: all 404 (INV-5, API-02).
    for org, user in ((ORG_C, ben), (ORG_B, org_b["sub-old"]), (ORG_B, ORG_C)):
        response = await client.put(
            _roles_url(org, user), headers=_headers("sub-ada+mfa", ORG_B), json=body
        )
        assert response.status_code == 404


# --- DELETE /organizations/{org_id}/members/{user_id} ----------------------------------------


def _member_url(org: UUID, user: UUID) -> str:
    return f"{PREFIX}/organizations/{org}/members/{user}"


async def test_administrator_revokes_a_membership(
    kimoko_postgres_at_head: KimokoPostgres, client: httpx.AsyncClient, org_b: dict[str, UUID]
):
    headers = _headers("sub-ada+mfa", ORG_B)
    response = await client.delete(_member_url(ORG_B, org_b["sub-cy"]), headers=headers)
    assert response.status_code == 204
    url, _ = _members("sub-ada+mfa")
    listed = (await client.get(url, headers=headers)).json()["items"]
    assert "sub-cy@example.org" not in [m["email"] for m in listed]
    # The former member no longer reaches the organisation, and a second removal is a 404.
    assert (await client.get(url, headers=_headers("sub-cy+mfa", ORG_B))).status_code == 404
    again = await client.delete(_member_url(ORG_B, org_b["sub-cy"]), headers=headers)
    assert again.status_code == 404
    [entry] = await journal(kimoko_postgres_at_head, ORG_B)
    assert (entry.operation, entry.object_type, entry.details) == (
        "MEMBERSHIP_REVOKED",
        "membership",
        {"user_id": str(org_b["sub-cy"]), "roles": ["archivist", "author"]},
    )


async def test_the_last_administrator_cannot_be_removed(
    client: httpx.AsyncClient, org_b: dict[str, UUID]
):
    response = await client.delete(
        _member_url(ORG_B, org_b["sub-ada"]), headers=_headers("sub-ada+mfa", ORG_B)
    )
    assert response.status_code == 409
    assert response.json()["code"] == "LAST_ORG_ADMIN"


async def test_two_administrators_removing_each_other_keep_one(
    client: httpx.AsyncClient, org_b: dict[str, UUID]
):
    ada, ben = org_b["sub-ada"], org_b["sub-ben"]
    await client.put(
        _roles_url(ORG_B, ben),
        headers=_headers("sub-ada+mfa", ORG_B),
        json={"roles": ["org_admin"]},
    )
    # API-05 under concurrency: the lock per organisation serialises both removals.
    first, second = await asyncio.gather(
        client.delete(_member_url(ORG_B, ben), headers=_headers("sub-ada+mfa", ORG_B)),
        client.delete(_member_url(ORG_B, ada), headers=_headers("sub-ben+mfa", ORG_B)),
    )
    statuses = sorted([first.status_code, second.status_code])
    assert statuses in ([204, 404], [204, 409])
    survivors = [
        token
        for token in ("sub-ada+mfa", "sub-ben+mfa")
        if (await client.get(*_members(token)[:1], headers=_members(token)[1])).status_code == 200
    ]
    assert len(survivors) == 1
