"""Just-in-time provisioning and authentication (SECURITY_MODEL.md §4.4, DATABASE_DESIGN.md §6).

Real PostgreSQL with the application role `app_rw`. The service commits, so the rows it creates
are removed by `app_owner` after each test: the database is shared with the other tests.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import httpx
import pytest
from fastapi import Depends, FastAPI
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import create_engine, session_factory
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.problem_handlers import install_problem_handlers
from kimoko.core.security.tokens import TokenSettings, TokenVerifier, VerifiedToken
from kimoko.modules.identity.api import AuthenticatedUser, AuthenticationService, authenticated_user
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

MAIN_ORG = UUID("0193a1b2-0000-7000-8000-0000000002a1")


def _token(subject: str = "sub-jit", *, mfa: bool = False) -> VerifiedToken:
    return VerifiedToken(
        subject=subject,
        email=f"{subject}@example.org",
        display_name="Membre fictif",
        locale="fr",
        mfa=mfa,
    )


async def _owner(pg: KimokoPostgres) -> asyncpg.Connection:
    return await asyncpg.connect(pg.dsn("app_owner", "kimoko_private"))


async def _clean(pg: KimokoPostgres) -> None:
    conn = await _owner(pg)
    try:
        async with conn.transaction():
            # FORCE ROW LEVEL SECURITY applies to the owner too: one organization at a time.
            for (org,) in await conn.fetch("SELECT id FROM app.organization"):
                await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
                await conn.execute("DELETE FROM app.membership_role")
                await conn.execute("DELETE FROM app.membership")
            await conn.execute("DELETE FROM app.app_user")
            await conn.execute("DELETE FROM app.organization")
    finally:
        await conn.close()


@pytest.fixture
async def sessions(
    kimoko_postgres_at_head: KimokoPostgres,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    pg = kimoko_postgres_at_head
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=5,
    )
    try:
        yield session_factory(engine)
    finally:
        await engine.dispose()
        await _clean(pg)


@pytest.fixture
async def main_org(
    kimoko_postgres_at_head: KimokoPostgres, sessions: async_sessionmaker[AsyncSession]
) -> UUID:
    conn = await _owner(kimoko_postgres_at_head)
    try:
        await conn.execute(
            "INSERT INTO app.organization (id, slug, name, is_main, hosting_country)"
            " VALUES ($1, 'plateforme', 'Organisation principale', true, 'CG')",
            MAIN_ORG,
        )
    finally:
        await conn.close()
    return MAIN_ORG


async def _memberships(pg: KimokoPostgres, org: UUID) -> list[tuple[str, str]]:
    conn = await _owner(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
            rows = await conn.fetch(
                "SELECT u.keycloak_sub, r.role_code FROM app.membership m"
                " JOIN app.membership_role r ON r.membership_id = m.id"
                " JOIN app.app_user u ON u.id = m.user_id ORDER BY 1"
            )
    finally:
        await conn.close()
    return [(row[0], row[1]) for row in rows]


async def test_unknown_subject_becomes_visitor_of_the_main_organization(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    main_org: UUID,
):
    user = await AuthenticationService(sessions).authenticate(_token(mfa=True))
    assert (user.subject, user.display_name, user.locale, user.mfa) == (
        "sub-jit",
        "Membre fictif",
        "fr",
        True,
    )
    assert await _memberships(kimoko_postgres_at_head, main_org) == [("sub-jit", "visitor")]
    # Second call: same member, nothing new; the second factor is read from each token.
    again = await AuthenticationService(sessions).authenticate(_token())
    assert again.id == user.id
    assert again.mfa is False
    assert await _memberships(kimoko_postgres_at_head, main_org) == [("sub-jit", "visitor")]


async def test_concurrent_first_calls_provision_once(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    main_org: UUID,
):
    service = AuthenticationService(sessions)
    users = await asyncio.gather(*(service.authenticate(_token("sub-race")) for _ in range(8)))
    assert len({user.id for user in users}) == 1
    assert await _memberships(kimoko_postgres_at_head, main_org) == [("sub-race", "visitor")]


async def test_disabled_account_is_unauthenticated(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    main_org: UUID,
):
    user = await AuthenticationService(sessions).authenticate(_token("sub-off"))
    conn = await _owner(kimoko_postgres_at_head)
    try:
        await conn.execute("UPDATE app.app_user SET disabled_at = now() WHERE id = $1", user.id)
    finally:
        await conn.close()
    with pytest.raises(KimokoError) as refused:
        await AuthenticationService(sessions).authenticate(_token("sub-off"))
    assert refused.value.code is ErrorCode.UNAUTHENTICATED


async def test_without_main_organization_nobody_is_provisioned(
    kimoko_postgres_at_head: KimokoPostgres, sessions: async_sessionmaker[AsyncSession]
):
    with pytest.raises(KimokoError) as refused:
        await AuthenticationService(sessions).authenticate(_token("sub-early"))
    assert refused.value.code is ErrorCode.SERVICE_UNAVAILABLE
    conn = await _owner(kimoko_postgres_at_head)
    try:
        assert await conn.fetchval("SELECT count(*) FROM app.app_user") == 0
    finally:
        await conn.close()


class _StubVerifier(TokenVerifier):
    """Accepts the token `good` only (signatures are tested in tests/unit/core/test_tokens.py)."""

    def __init__(self) -> None:
        settings = TokenSettings("https://issuer", "kimoko-api", "http://jwks", 300, frozenset())
        super().__init__(settings, httpx.AsyncClient())

    async def verify(self, token: str) -> VerifiedToken:
        if token != "good":
            raise KimokoError(ErrorCode.UNAUTHENTICATED)
        return _token("sub-http", mfa=True)


async def test_dependency_resolves_the_member(
    sessions: async_sessionmaker[AsyncSession], main_org: UUID
):
    app = FastAPI()
    install_problem_handlers(app)
    app.state.token_verifier = _StubVerifier()
    app.state.sessions = sessions

    @app.get("/whoami")
    async def whoami(user: AuthenticatedUser = Depends(authenticated_user)) -> dict[str, object]:  # noqa: B008
        return {"subject": user.subject, "mfa": user.mfa}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        ok = await client.get("/whoami", headers={"Authorization": "Bearer good"})
        assert ok.status_code == 200
        assert ok.json() == {"subject": "sub-http", "mfa": True}
        for headers in ({}, {"Authorization": "Bearer bad"}, {"Authorization": "Basic good"}):
            refused = await client.get("/whoami", headers=headers)
            assert refused.status_code == 401
            assert refused.json()["code"] == "UNAUTHENTICATED"
            assert refused.headers["www-authenticate"] == 'Bearer error="invalid_token"'
