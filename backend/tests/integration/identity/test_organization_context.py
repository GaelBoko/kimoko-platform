"""Active organisation (`X-Organization-Id`) and `AccessPolicy` through the FastAPI dependencies
(API_SPECIFICATION.md §3.1, SECURITY_MODEL.md §6, §7; INV-5, API-02, SEC-01).

Two organisations: A (main) and B. Real PostgreSQL with `app_rw`; the roles are read under RLS.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

import httpx
import pytest
from fastapi import Depends, FastAPI, Response
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import ids
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.problem_handlers import install_problem_handlers
from kimoko.core.security.access import AccessPolicy, PolicyRegistry
from kimoko.core.security.permissions import Permission
from kimoko.core.security.tokens import TokenSettings, TokenVerifier, VerifiedToken
from kimoko.core.tenancy import TenantContext
from kimoko.modules.identity.api import (
    ORGANIZATION_HEADER,
    AuthenticationService,
    access_policy,
    organization_context,
)
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity.conftest import owner_connection

pytestmark = pytest.mark.docker

ORG_B = UUID("0193a1b2-0000-7000-8000-0000000002b2")
UNKNOWN_ORG = UUID("0193a1b2-0000-7000-8000-0000000002ff")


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


async def _add_org_b(pg: KimokoPostgres) -> None:
    conn = await owner_connection(pg)
    try:
        await conn.execute(
            "INSERT INTO app.organization (id, slug, name, hosting_country)"
            " VALUES ($1, 'org-b', 'Organisation B', 'CG')",
            ORG_B,
        )
    finally:
        await conn.close()


async def _grant(pg: KimokoPostgres, org: UUID, user: UUID, *roles: str) -> UUID:
    """Active membership of `user` in `org` with `roles` (created by the owner, under RLS)."""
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
    assert isinstance(membership, UUID)
    return membership


async def _revoke(pg: KimokoPostgres, org: UUID, membership: UUID) -> None:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
            await conn.execute(
                "UPDATE app.membership SET revoked_at = now() WHERE id = $1", membership
            )
    finally:
        await conn.close()


@pytest.fixture
async def client(
    sessions: async_sessionmaker[AsyncSession], main_org: UUID
) -> AsyncIterator[httpx.AsyncClient]:
    app = FastAPI()
    install_problem_handlers(app)
    app.state.token_verifier = _StubVerifier()
    app.state.sessions = sessions
    app.state.policies = PolicyRegistry()

    @app.get("/context")
    async def context(
        ctx: Annotated[TenantContext, Depends(organization_context)],
    ) -> dict[str, object]:
        return {"organization_id": str(ctx.organization_id), "roles": sorted(ctx.roles)}

    @app.post("/members-admin", status_code=204)
    async def members_admin(policy: Annotated[AccessPolicy, Depends(access_policy)]) -> Response:
        policy.require(Permission.ORG_MEMBERS_MANAGE)
        return Response(status_code=204)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


async def _user_id(sessions: async_sessionmaker[AsyncSession], subject: str) -> UUID:
    return (await AuthenticationService(sessions).authenticate(_verified(subject))).id


def _headers(token: str, org: UUID | str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if org is not None:
        headers[ORGANIZATION_HEADER] = str(org)
    return headers


async def test_member_gets_the_context_of_the_active_organization(
    client: httpx.AsyncClient, main_org: UUID
):
    response = await client.get("/context", headers=_headers("sub-alice", main_org))
    assert response.status_code == 200
    assert response.json() == {"organization_id": str(main_org), "roles": ["visitor"]}


async def test_missing_header_is_organization_required(client: httpx.AsyncClient):
    response = await client.get("/context", headers=_headers("sub-alice"))
    assert response.status_code == 400
    assert response.json()["code"] == "ORGANIZATION_REQUIRED"


async def test_authentication_comes_before_the_organization(
    client: httpx.AsyncClient, main_org: UUID
):
    response = await client.get("/context", headers={ORGANIZATION_HEADER: str(main_org)})
    assert response.status_code == 401


async def test_malformed_header_is_a_validation_error(client: httpx.AsyncClient):
    response = await client.get("/context", headers=_headers("sub-alice", "not-a-uuid"))
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


async def test_other_organization_is_not_found_like_an_unknown_one(
    kimoko_postgres_at_head: KimokoPostgres, client: httpx.AsyncClient
):
    """INV-5, API-02: B asked by a member of A only → 404, same body as an unknown org."""
    await _add_org_b(kimoko_postgres_at_head)
    other = await client.get("/context", headers=_headers("sub-alice", ORG_B))
    unknown = await client.get("/context", headers=_headers("sub-alice", UNKNOWN_ORG))
    assert other.status_code == unknown.status_code == 404
    volatile = {"request_id", "instance"}
    body_other = {k: v for k, v in other.json().items() if k not in volatile}
    body_unknown = {k: v for k, v in unknown.json().items() if k not in volatile}
    assert body_other == body_unknown
    assert body_other["code"] == "NOT_FOUND"


async def test_roles_are_those_of_the_active_organization_only(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
    main_org: UUID,
):
    await _add_org_b(kimoko_postgres_at_head)
    bob = await _user_id(sessions, "sub-bob")
    await _grant(kimoko_postgres_at_head, ORG_B, bob, "author", "archivist")
    in_b = await client.get("/context", headers=_headers("sub-bob", ORG_B))
    in_a = await client.get("/context", headers=_headers("sub-bob", main_org))
    assert in_b.json()["roles"] == ["archivist", "author"]
    assert in_a.json()["roles"] == ["visitor"]


async def test_revoked_membership_loses_the_organization(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
):
    await _add_org_b(kimoko_postgres_at_head)
    carol = await _user_id(sessions, "sub-carol")
    membership = await _grant(kimoko_postgres_at_head, ORG_B, carol, "author")
    assert (await client.get("/context", headers=_headers("sub-carol", ORG_B))).status_code == 200
    await _revoke(kimoko_postgres_at_head, ORG_B, membership)
    response = await client.get("/context", headers=_headers("sub-carol", ORG_B))
    assert response.status_code == 404


async def test_membership_without_role_exists_but_grants_nothing(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
):
    await _add_org_b(kimoko_postgres_at_head)
    dan = await _user_id(sessions, "sub-dan")
    await _grant(kimoko_postgres_at_head, ORG_B, dan)
    response = await client.get("/context", headers=_headers("sub-dan", ORG_B))
    assert response.json()["roles"] == []
    refused = await client.post("/members-admin", headers=_headers("sub-dan", ORG_B))
    assert refused.status_code == 403
    assert refused.json()["code"] == "FORBIDDEN_ACTION"


async def test_administration_needs_the_role_and_the_second_factor(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
    main_org: UUID,
):
    """SEC-01: `org_admin` without second factor → 403 MFA_REQUIRED; a visitor → 403."""
    await _add_org_b(kimoko_postgres_at_head)
    erin = await _user_id(sessions, "sub-erin")
    await _grant(kimoko_postgres_at_head, ORG_B, erin, "org_admin")

    without = await client.post("/members-admin", headers=_headers("sub-erin", ORG_B))
    assert without.status_code == 403
    assert without.json()["code"] == "MFA_REQUIRED"
    allowed = await client.post("/members-admin", headers=_headers("sub-erin+mfa", ORG_B))
    assert allowed.status_code == 204
    # Her role in B gives nothing in A, where she is a visitor.
    visitor = await client.post("/members-admin", headers=_headers("sub-erin+mfa", main_org))
    assert visitor.status_code == 403
    assert visitor.json()["code"] == "FORBIDDEN_ACTION"
    # And nothing at all in an organisation she does not belong to.
    stranger = await client.post("/members-admin", headers=_headers("sub-erin+mfa", UNKNOWN_ORG))
    assert stranger.status_code == 404


async def test_policy_dependency_without_registry_is_unavailable(
    sessions: async_sessionmaker[AsyncSession], main_org: UUID
):
    app = FastAPI()
    install_problem_handlers(app)
    app.state.token_verifier = _StubVerifier()
    app.state.sessions = sessions

    @app.post("/action", status_code=204)
    async def action(policy: Annotated[AccessPolicy, Depends(access_policy)]) -> Response:
        return Response(status_code=204)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.post("/action", headers=_headers("sub-alice", main_org))
    assert response.status_code == 503
