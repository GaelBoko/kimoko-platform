"""`GET /me`, `PATCH /me`, `GET /organizations/{org_id}` through the real private application
(API_SPECIFICATION.md §8.1; INV-5, API-02, API-04, SEC-01, H-29).

Real PostgreSQL with `app_rw`: memberships are read in the personal scope (H-25), the
organisation under the RLS of the active organisation.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import ids
from kimoko.core.db import create_engine
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.tokens import TokenSettings, TokenVerifier, VerifiedToken
from kimoko.main_api import PREFIX, build_app
from kimoko.modules.identity.api import ORGANIZATION_HEADER, AuthenticationService
from tests.fixtures.audit import journal, operations
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

ORG_B = UUID("0193a1b2-0000-7000-8000-0000000003b2")
ORG_C = UUID("0193a1b2-0000-7000-8000-0000000003c3")
# Canary (CLAUDE.md §11): a value of B's settings that no member of A may ever receive.
CANARY = "CANARI-E15B-7f3a9c"


def _verified(token: str) -> VerifiedToken:
    """Token `<subject>` or `<subject>+mfa` (signatures are tested in test_tokens.py)."""
    subject, _, factor = token.partition("+")
    return VerifiedToken(
        subject=subject,
        email=f"{subject}@example.org",
        display_name="Membre fictif",
        locale="fr",
        mfa=factor == "mfa",
    )


class _StubVerifier(TokenVerifier):
    def __init__(self) -> None:
        settings = TokenSettings("https://issuer", "kimoko-api", "http://jwks", 300, frozenset())
        super().__init__(settings, httpx.AsyncClient())

    async def verify(self, token: str) -> VerifiedToken:
        if not token.startswith("sub-"):
            raise KimokoError(ErrorCode.UNAUTHENTICATED)
        return _verified(token)


async def _add_organization(pg: KimokoPostgres, org: UUID, slug: str, settings: str) -> None:
    conn = await owner_connection(pg)
    try:
        await conn.execute(
            "INSERT INTO app.organization (id, slug, name, hosting_country, settings,"
            " public_profile) VALUES ($1, $2, $3, 'CG', $4::jsonb, '{\"motto\": \"Kimoko\"}')",
            org,
            slug,
            f"Organisation {slug}",
            settings,
        )
    finally:
        await conn.close()


async def _grant(pg: KimokoPostgres, org: UUID, user: UUID, *roles: str) -> None:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
            membership = await conn.fetchval(
                "INSERT INTO app.membership (id, organization_id, user_id) VALUES ($1, $2, $3)"
                " ON CONFLICT (organization_id, user_id) DO UPDATE SET revoked_at = NULL"
                " RETURNING id",
                ids.new_id(),
                org,
                user,
            )
            for role in roles:
                await conn.execute(
                    "INSERT INTO app.membership_role (membership_id, organization_id, role_code)"
                    " VALUES ($1, $2, $3) ON CONFLICT DO NOTHING",
                    membership,
                    org,
                    role,
                )
    finally:
        await conn.close()


async def _revoke(pg: KimokoPostgres, org: UUID, user: UUID) -> None:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
            await conn.execute(
                "UPDATE app.membership SET revoked_at = now() WHERE user_id = $1", user
            )
    finally:
        await conn.close()


async def _platform_role(pg: KimokoPostgres, user: UUID, role: str) -> None:
    conn = await owner_connection(pg)
    try:
        await conn.execute(
            "INSERT INTO app.platform_role (user_id, role_code) VALUES ($1, $2)", user, role
        )
    finally:
        await conn.close()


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
    await _add_organization(pg, ORG_B, "org-b", f'{{"secret_label": "{CANARY}"}}')
    await _add_organization(pg, ORG_C, "org-c", "{}")
    transport = httpx.ASGITransport(app=build_app(engine, verifier=_StubVerifier()))
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
    finally:
        await engine.dispose()


async def _user_id(sessions: async_sessionmaker[AsyncSession], subject: str) -> UUID:
    return (await AuthenticationService(sessions).authenticate(_verified(subject))).id


def _headers(token: str, org: UUID | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if org is not None:
        headers[ORGANIZATION_HEADER] = str(org)
    return headers


# --- GET /me ---------------------------------------------------------------------------------


async def test_me_of_a_new_account_is_a_visitor_of_the_main_organization(
    client: httpx.AsyncClient, main_org: UUID
):
    response = await client.get(f"{PREFIX}/me", headers=_headers("sub-alice"))
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "sub-alice@example.org"
    assert body["orcid"] is None
    assert body["locale"] == "fr"
    assert body["platform_roles"] == []
    assert body["memberships"] == [
        {
            "organization": {
                "id": str(main_org),
                "slug": "plateforme",
                "name": "Organisation principale",
                "is_main": True,
            },
            "roles": ["visitor"],
        }
    ]
    assert body["default_organization_id"] == str(main_org)


async def test_me_lists_active_memberships_only_and_proposes_a_default(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
    main_org: UUID,
):
    pg = kimoko_postgres_at_head
    bob = await _user_id(sessions, "sub-bob")
    await _grant(pg, ORG_B, bob, "author", "archivist")
    await _grant(pg, ORG_C, bob, "author")
    await _revoke(pg, ORG_C, bob)
    await _platform_role(pg, bob, "platform_operator")

    body = (await client.get(f"{PREFIX}/me", headers=_headers("sub-bob"))).json()
    by_org = {m["organization"]["id"]: m["roles"] for m in body["memberships"]}
    assert by_org == {str(main_org): ["visitor"], str(ORG_B): ["archivist", "author"]}
    assert body["default_organization_id"] == str(ORG_B)
    assert body["platform_roles"] == ["platform_operator"]
    assert CANARY not in str(body)


async def test_me_does_not_show_other_members(
    sessions: async_sessionmaker[AsyncSession], client: httpx.AsyncClient
):
    await _user_id(sessions, "sub-carol")
    body = (await client.get(f"{PREFIX}/me", headers=_headers("sub-dan"))).json()
    assert "carol" not in str(body)
    assert len(body["memberships"]) == 1


async def test_me_requires_authentication(client: httpx.AsyncClient):
    assert (await client.get(f"{PREFIX}/me")).status_code == 401
    assert (await client.get(f"{PREFIX}/me", headers=_headers("bad"))).status_code == 401


# --- PATCH /me -------------------------------------------------------------------------------


async def test_patch_me_changes_only_the_fields_sent(
    client: httpx.AsyncClient, kimoko_postgres_at_head: KimokoPostgres, main_org: UUID
):
    headers = _headers("sub-erin")
    first = await client.patch(
        f"{PREFIX}/me",
        headers=headers,
        json={"display_name": " Erin  Nsimba ", "orcid": "0000-0002-1825-0097", "locale": "en"},
    )
    assert first.status_code == 200
    assert (first.json()["display_name"], first.json()["orcid"], first.json()["locale"]) == (
        "Erin Nsimba",
        "0000-0002-1825-0097",
        "en",
    )
    second = await client.patch(f"{PREFIX}/me", headers=headers, json={"orcid": None})
    assert (second.json()["display_name"], second.json()["orcid"], second.json()["locale"]) == (
        "Erin Nsimba",
        None,
        "en",
    )
    assert (await client.get(f"{PREFIX}/me", headers=headers)).json() == second.json()
    # INV-6: in the main organisation's chain, the names of the fields, never their values.
    entries = await journal(kimoko_postgres_at_head, main_org)
    assert operations(entries) == [
        "USER_PROVISIONED",
        "USER_PROFILE_UPDATED",
        "USER_PROFILE_UPDATED",
    ]
    assert [e.details for e in entries[1:]] == [
        {"fields": ["display_name", "locale", "orcid"]},
        {"fields": ["orcid"]},
    ]
    assert "Erin" not in repr(entries)


@pytest.mark.parametrize(
    "body",
    [
        {"display_name": ""},
        {"orcid": "0000-0002-1825-0098"},
        {"locale": "de"},
        {"email": "pirate@example.org"},
    ],
)
async def test_patch_me_refuses_invalid_fields(client: httpx.AsyncClient, body: dict[str, object]):
    response = await client.patch(f"{PREFIX}/me", headers=_headers("sub-fanta"), json=body)
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    me = (await client.get(f"{PREFIX}/me", headers=_headers("sub-fanta"))).json()
    assert me["email"] == "sub-fanta@example.org"
    assert me["display_name"] == "Membre fictif"


# --- GET /organizations/{org_id} -------------------------------------------------------------


async def test_member_reads_the_active_organization_without_its_settings(
    client: httpx.AsyncClient, main_org: UUID
):
    response = await client.get(
        f"{PREFIX}/organizations/{main_org}", headers=_headers("sub-gael", main_org)
    )
    assert response.status_code == 200
    body = response.json()
    assert body["slug"] == "plateforme"
    assert body["is_main"] is True
    assert body["hosting_country"] == "CG"
    assert body["settings"] is None
    assert body["can"] == {"manage_members": False, "manage_settings": False}


async def test_org_admin_reads_settings_with_the_second_factor_only(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
):
    admin = await _user_id(sessions, "sub-hawa")
    await _grant(kimoko_postgres_at_head, ORG_B, admin, "org_admin")
    url = f"{PREFIX}/organizations/{ORG_B}"

    with_mfa = (await client.get(url, headers=_headers("sub-hawa+mfa", ORG_B))).json()
    assert with_mfa["settings"] == {"secret_label": CANARY}
    assert with_mfa["public_profile"] == {"motto": "Kimoko"}
    assert with_mfa["can"] == {"manage_members": True, "manage_settings": True}

    # SEC-01: without the second factor the settings are left out, the rest is still readable;
    # `can` still offers the actions so that the interface proposes a reconnection (API-04).
    without = await client.get(url, headers=_headers("sub-hawa", ORG_B))
    assert without.status_code == 200
    assert without.json()["settings"] is None
    assert CANARY not in without.text


async def test_other_organization_is_not_found_like_an_unknown_one(
    sessions: async_sessionmaker[AsyncSession], client: httpx.AsyncClient, main_org: UUID
):
    """INV-5, API-02: a member of A only asking for B → 404, whatever the header says."""
    await _user_id(sessions, "sub-ines")
    unknown = UUID("0193a1b2-0000-7000-8000-0000000003ff")
    answers = [
        await client.get(f"{PREFIX}/organizations/{ORG_B}", headers=_headers("sub-ines", ORG_B)),
        await client.get(f"{PREFIX}/organizations/{ORG_B}", headers=_headers("sub-ines", main_org)),
        await client.get(
            f"{PREFIX}/organizations/{unknown}", headers=_headers("sub-ines", main_org)
        ),
    ]
    for response in answers:
        assert response.status_code == 404
        assert response.json()["code"] == "NOT_FOUND"
        assert CANARY not in response.text


async def test_path_must_match_the_active_organization(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
    main_org: UUID,
):
    """Member of A and B: B is read only with B as active organisation (one context per call)."""
    jules = await _user_id(sessions, "sub-jules")
    await _grant(kimoko_postgres_at_head, ORG_B, jules, "org_admin")
    crossed = await client.get(
        f"{PREFIX}/organizations/{ORG_B}", headers=_headers("sub-jules+mfa", main_org)
    )
    assert crossed.status_code == 404
    assert CANARY not in crossed.text


async def test_organization_requires_the_header(client: httpx.AsyncClient, main_org: UUID):
    response = await client.get(f"{PREFIX}/organizations/{main_org}", headers=_headers("sub-kim"))
    assert response.status_code == 400
    assert response.json()["code"] == "ORGANIZATION_REQUIRED"
