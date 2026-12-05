"""Invitations through the real private application: invite, see in `GET /me`, accept
(API_SPECIFICATION.md §8.1, SECURITY_MODEL.md §4.4; H-28, INV-4, INV-5, API-02, SEC-01, DEP-14).

Real PostgreSQL with `app_rw`: invitations are written under the RLS of the inviting
organisation and read by the invited person in their personal scope (`own_invitation`).
"""

from __future__ import annotations

import asyncio
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.main_api import PREFIX
from kimoko.modules.identity.services.identity_provider import IdentityAccount
from tests.fixtures.audit import journal
from tests.fixtures.identity import owner_connection
from tests.fixtures.keycloak import InMemoryIdentityProvider
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity import test_members_api
from tests.integration.identity.test_me_api import (
    ORG_B,
    ORG_C,
    _grant,
    _headers,
    _user_id,
)

pytestmark = pytest.mark.docker

# The application of the member tests (stub tokens, in-memory identity provider).
client = test_members_api.client

ADMIN = "sub-ada+mfa"
# Canary (CLAUDE.md §11): an invitation of C that must never show outside its addressee.
CANARY = "canari-e15e@example.org"


@pytest.fixture
async def admins(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
) -> dict[str, UUID]:
    """B: an administrator and an author; C: an administrator."""
    pg = kimoko_postgres_at_head
    users = {s: await _user_id(sessions, s) for s in ("sub-ada", "sub-ben", "sub-cleo")}
    await _grant(pg, ORG_B, users["sub-ada"], "org_admin")
    await _grant(pg, ORG_B, users["sub-ben"], "author")
    await _grant(pg, ORG_C, users["sub-cleo"], "org_admin")
    return users


def _account(provider: InMemoryIdentityProvider, subject: str, *, needs_setup: bool) -> None:
    """An identity account whose stub token is `subject` (e-mail `<subject>@example.org`)."""
    email = f"{subject}@example.org"
    provider.accounts[email] = IdentityAccount(subject, email, needs_setup=needs_setup)


async def _invite(
    client: httpx.AsyncClient,
    email: str,
    roles: list[str],
    *,
    token: str = ADMIN,
    org: UUID = ORG_B,
    path_org: UUID | None = None,
) -> httpx.Response:
    return await client.post(
        f"{PREFIX}/organizations/{path_org or org}/invitations",
        json={"email": email, "roles": roles},
        headers=_headers(token, org),
    )


async def _me(client: httpx.AsyncClient, token: str) -> dict[str, object]:
    response = await client.get(f"{PREFIX}/me", headers=_headers(token))
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, dict)
    return body


async def _accept(
    client: httpx.AsyncClient,
    token: str,
    invitation: str,
) -> httpx.Response:
    return await client.post(
        f"{PREFIX}/me/invitations/{invitation}:accept", headers=_headers(token)
    )


# --- Invite ----------------------------------------------------------------------------------


async def test_invite_a_new_address_creates_the_account_and_sends_the_setup_email(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    response = await _invite(client, "  Zoe.Nouvelle@Example.ORG ", ["author"])
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "zoe.nouvelle@example.org"
    assert body["roles"] == ["author"]
    assert {"id", "expires_at"} <= body.keys()
    account = identity_provider.accounts["zoe.nouvelle@example.org"]
    assert identity_provider.setup_emails == [account.subject]
    assert identity_provider.mfa_required == set()


async def test_an_account_that_finished_its_setup_gets_no_setup_email(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    _account(identity_provider, "sub-dan", needs_setup=False)
    assert (await _invite(client, "sub-dan@example.org", ["author"])).status_code == 201
    assert identity_provider.setup_emails == []


async def test_a_sensitive_role_requires_the_second_factor_at_once(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    _account(identity_provider, "sub-dan", needs_setup=False)
    response = await _invite(client, "sub-dan@example.org", ["archivist", "author"])
    assert response.status_code == 201
    assert response.json()["roles"] == ["archivist", "author"]
    assert identity_provider.mfa_required == {"sub-dan"}


async def test_inviting_again_updates_the_pending_invitation(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    first = (await _invite(client, "zoe@example.org", ["author"])).json()
    second = (await _invite(client, "ZOE@example.org", ["archivist"])).json()
    assert second["id"] == first["id"]
    assert second["roles"] == ["archivist"]
    assert second["expires_at"] >= first["expires_at"]
    # The setup link is sent again: the previous one may have expired (3 days).
    assert len(identity_provider.setup_emails) == 2


async def test_an_active_member_cannot_be_invited(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    response = await _invite(client, "SUB-BEN@example.org", ["archivist"])
    assert response.status_code == 409
    assert response.json()["code"] == "MEMBER_ALREADY_EXISTS"
    # Matched on the account too, whatever the address recorded in the profile.
    identity_provider.accounts["ben.autre@example.org"] = IdentityAccount(
        "sub-ben", "ben.autre@example.org"
    )
    response = await _invite(client, "ben.autre@example.org", ["archivist"])
    assert response.json()["code"] == "MEMBER_ALREADY_EXISTS"
    assert identity_provider.setup_emails == []


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"email": "pas-une-adresse", "roles": []}, "email"),
        ({"email": "zoe@example.org", "roles": ["visitor"]}, "roles"),  # main organisation only
        ({"email": "zoe@example.org", "roles": ["validator"]}, "roles"),  # phase 2
        ({"email": "zoe@example.org", "roles": ["platform_operator"]}, "roles"),
        ({"email": "zoe@example.org", "roles": ["guest_contributor"]}, "roles"),
        ({"email": "zoe@example.org", "roles": ["author"], "extra": 1}, "extra"),
    ],
)
async def test_invalid_requests_are_refused(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
    body: dict[str, object],
    field: str,
):
    response = await client.post(
        f"{PREFIX}/organizations/{ORG_B}/invitations", json=body, headers=_headers(ADMIN, ORG_B)
    )
    assert response.status_code == 422
    assert field in str(response.json()["errors"])
    assert identity_provider.accounts == {}


async def test_rights_are_checked_before_anything_else(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    no_mfa = await _invite(client, "zoe@example.org", ["author"], token="sub-ada")
    assert (no_mfa.status_code, no_mfa.json()["code"]) == (403, "MFA_REQUIRED")
    author = await _invite(client, "zoe@example.org", ["author"], token="sub-ben+mfa")
    assert (author.status_code, author.json()["code"]) == (403, "FORBIDDEN_ACTION")
    # INV-5, API-02: another organisation in the path is not found, even for its own admin.
    other = await _invite(client, "zoe@example.org", ["author"], path_org=ORG_C)
    assert other.status_code == 404
    assert identity_provider.accounts == {}


# --- See and accept --------------------------------------------------------------------------


async def test_invited_person_sees_then_accepts_the_invitation(
    kimoko_postgres_at_head: KimokoPostgres,
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    _account(identity_provider, "sub-zoe", needs_setup=True)
    invitation = (await _invite(client, "sub-zoe@example.org", ["archivist", "author"])).json()

    me = await _me(client, "sub-zoe")
    assert me["pending_invitations"] == [
        {
            "id": invitation["id"],
            "organization": {
                "id": str(ORG_B),
                "slug": "org-b",
                "name": "Organisation org-b",
                "is_main": False,
            },
            "roles": ["archivist", "author"],
            "expires_at": invitation["expires_at"],
        }
    ]
    assert [m["organization"]["slug"] for m in me["memberships"]] == ["plateforme"]

    accepted = await _accept(client, "sub-zoe", invitation["id"])
    assert accepted.status_code == 200
    assert accepted.json() == {
        "organization": {
            "id": str(ORG_B),
            "slug": "org-b",
            "name": "Organisation org-b",
            "is_main": False,
        },
        "roles": ["archivist", "author"],
    }
    assert "sub-zoe" in identity_provider.mfa_required

    me = await _me(client, "sub-zoe")
    assert me["pending_invitations"] == []
    assert [m["organization"]["slug"] for m in me["memberships"]] == ["plateforme", "org-b"]
    # Accepted once: a second attempt finds nothing (404, never a second membership).
    assert (await _accept(client, "sub-zoe", invitation["id"])).status_code == 404
    members = await client.get(
        f"{PREFIX}/organizations/{ORG_B}/members", headers=_headers(ADMIN, ORG_B)
    )
    assert ("sub-zoe@example.org", ["archivist", "author"]) in [
        (m["email"], m["roles"]) for m in members.json()["items"]
    ]
    # INV-6: both steps in B's chain, on the invitation; never the address (SEC-06).
    invited, accepted_entry = await journal(kimoko_postgres_at_head, ORG_B)
    zoe = await _user_id_of(kimoko_postgres_at_head, "sub-zoe")
    assert (invited.operation, invited.actor_id, invited.details) == (
        "USER_INVITED",
        admins["sub-ada"],
        {"roles": ["archivist", "author"]},
    )
    assert (accepted_entry.operation, accepted_entry.actor_id, accepted_entry.actor_role) == (
        "INVITATION_ACCEPTED",
        zoe,
        None,
    )
    assert accepted_entry.details["roles"] == ["archivist", "author"]
    assert invited.object_id == accepted_entry.object_id == UUID(invitation["id"])
    assert "example.org" not in repr([invited, accepted_entry])


async def _user_id_of(pg: KimokoPostgres, subject: str) -> UUID:
    conn = await owner_connection(pg)
    try:
        value = await conn.fetchval("SELECT id FROM app.app_user WHERE keycloak_sub = $1", subject)
    finally:
        await conn.close()
    assert isinstance(value, UUID)
    return value


async def test_an_invitation_is_only_visible_to_its_addressee(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    identity_provider.accounts[CANARY] = IdentityAccount("sub-canari", CANARY)
    invitation = await _invite(client, CANARY, ["author"], token="sub-cleo+mfa", org=ORG_C)
    invitation_id = invitation.json()["id"]
    for token in ("sub-ada+mfa", "sub-ben", "sub-cleo+mfa"):
        me = await _me(client, token)
        assert me["pending_invitations"] == []
        assert CANARY not in str(me)
        assert (await _accept(client, token, invitation_id)).status_code == 404
    assert len((await _me(client, "sub-canari"))["pending_invitations"]) == 1


async def test_an_expired_invitation_is_gone(
    kimoko_postgres_at_head: KimokoPostgres,
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    _account(identity_provider, "sub-zoe", needs_setup=False)
    invitation_id = (await _invite(client, "sub-zoe@example.org", ["author"])).json()["id"]
    conn = await owner_connection(kimoko_postgres_at_head)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            await conn.execute(
                "UPDATE app.invitation SET created_at = now() - interval '20 days',"
                " expires_at = now() - interval '1 second'"
            )
    finally:
        await conn.close()
    assert (await _me(client, "sub-zoe"))["pending_invitations"] == []
    assert (await _accept(client, "sub-zoe", invitation_id)).status_code == 404
    # Inviting again reopens it with a new deadline (same id), and it can be accepted.
    again = await _invite(client, "sub-zoe@example.org", ["author"])
    assert again.status_code == 201
    assert again.json()["id"] == invitation_id
    assert (await _accept(client, "sub-zoe", invitation_id)).status_code == 200


async def test_a_revoked_member_comes_back_with_the_invited_roles(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    old = await _user_id(sessions, "sub-old")
    await _grant(kimoko_postgres_at_head, ORG_B, old, "author")
    removed = await client.delete(
        f"{PREFIX}/organizations/{ORG_B}/members/{old}", headers=_headers(ADMIN, ORG_B)
    )
    assert removed.status_code == 204
    _account(identity_provider, "sub-old", needs_setup=False)
    invitation_id = (await _invite(client, "sub-old@example.org", ["archivist"])).json()["id"]
    accepted = await _accept(client, "sub-old", invitation_id)
    assert accepted.status_code == 200
    assert accepted.json()["roles"] == ["archivist"]


async def test_two_concurrent_acceptances_make_one_membership(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    _account(identity_provider, "sub-zoe", needs_setup=False)
    invitation_id = (await _invite(client, "sub-zoe@example.org", ["author"])).json()["id"]
    first, second = await asyncio.gather(
        _accept(client, "sub-zoe", invitation_id), _accept(client, "sub-zoe", invitation_id)
    )
    assert sorted([first.status_code, second.status_code]) == [200, 404]


async def test_accepting_needs_an_authenticated_caller(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
):
    response = await client.post(f"{PREFIX}/me/invitations/{ORG_B}:accept")
    assert response.status_code == 401


# --- Idempotency-Key (E2.5b) -----------------------------------------------------------------


async def test_an_invitation_replayed_with_its_key_is_sent_once(
    kimoko_postgres_at_head: KimokoPostgres,
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    url = f"{PREFIX}/organizations/{ORG_B}/invitations"
    headers = {**_headers(ADMIN, ORG_B), "Idempotency-Key": "0193a1b2-invite-zoe"}
    body = {"email": "zoe@example.org", "roles": ["author"]}
    first = await client.post(url, json=body, headers=headers)
    again = await client.post(url, json=body, headers=headers)

    assert first.status_code == again.status_code == 201
    assert first.json() == again.json()
    # The replay neither invites again nor sends a second setup e-mail.
    assert len(identity_provider.setup_emails) == 1
    entries = await journal(kimoko_postgres_at_head, ORG_B)
    assert [e.operation for e in entries] == ["USER_INVITED"]

    other = await client.post(
        url, json={"email": "zoe@example.org", "roles": ["archivist"]}, headers=headers
    )
    assert (other.status_code, other.json()["code"]) == (409, "IDEMPOTENCY_KEY_REUSED")


async def test_an_acceptance_replayed_with_its_key_answers_the_same_membership(
    kimoko_postgres_at_head: KimokoPostgres,
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    _account(identity_provider, "sub-zoe", needs_setup=False)
    invitation_id = (await _invite(client, "sub-zoe@example.org", ["author"])).json()["id"]
    url = f"{PREFIX}/me/invitations/{invitation_id}:accept"
    headers = {**_headers("sub-zoe"), "Idempotency-Key": "0193a1b2-accept-zoe"}
    first = await client.post(url, headers=headers)
    # The answer was lost: the PWA sends the same key again and gets the same 200, not a 404.
    again = await client.post(url, headers=headers)

    assert first.status_code == again.status_code == 200
    assert first.json() == again.json()
    operations = [e.operation for e in await journal(kimoko_postgres_at_head, ORG_B)]
    assert operations.count("INVITATION_ACCEPTED") == 1
    # Without the key, the action runs again and the invitation is gone.
    assert (await _accept(client, "sub-zoe", invitation_id)).status_code == 404


async def test_a_refused_acceptance_stores_nothing_under_its_key(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
):
    _account(identity_provider, "sub-zoe", needs_setup=False)
    invitation_id = (await _invite(client, "sub-zoe@example.org", ["author"])).json()["id"]
    url = f"{PREFIX}/me/invitations/{invitation_id}:accept"
    key = {"Idempotency-Key": "0193a1b2-not-mine"}
    # Someone else's invitation: 404, nothing stored; keys are scoped by user (§5.1).
    refused = await client.post(url, headers={**_headers("sub-ben"), **key})
    assert refused.status_code == 404
    accepted = await client.post(url, headers={**_headers("sub-zoe"), **key})
    assert accepted.status_code == 200
