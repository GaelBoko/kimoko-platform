"""INV-5 — strict isolation between organisations; no implicit central access (CLAUDE.md §3).

Checked at both levels:

- **SQL direct**, role `app_rw`: with `app.current_org_id` = A, no row of B in any tenant table
  (list read from the catalogue), and the platform context sees no tenant row (DB-04);
- **API**: the real private application (`main_api.build_app`); a member of A asking for B gets
  the same 404 as for an unknown organisation, and the rows served in A's context never include
  B's.

The detailed RLS checks per table are in tests/security/test_rls_tenant_tables.py.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

import asyncpg
import httpx
import pytest
from fastapi import Depends
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import UnitOfWork, create_engine, session_factory
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.tokens import TokenSettings, TokenVerifier, VerifiedToken
from kimoko.core.tenancy import TenantContext
from kimoko.main_api import PREFIX, build_app
from kimoko.modules.identity.api import ORGANIZATION_HEADER, organization_context
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import (
    GLOBAL_ROW_POLICIES,
    ORG_A,
    USERS,
    seed_two_organizations,
    set_scope,
    tenant_tables,
)

pytestmark = pytest.mark.docker

OTHER_ORG = UUID("0193a1b2-0000-7000-8000-0000000005b1")
UNKNOWN_ORG = UUID("0193a1b2-0000-7000-8000-0000000005ff")
REGISTER_B = UUID("0193a1b2-0000-7000-8000-0000000005b4")


# --- SQL direct ------------------------------------------------------------------------------


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    transaction = conn.transaction()
    await transaction.start()
    await seed_two_organizations(conn)
    yield conn
    await transaction.rollback()
    await conn.close()


async def test_sql_org_a_sees_no_row_of_org_b_in_any_tenant_table(app_rw: asyncpg.Connection):
    tables = await tenant_tables(app_rw)
    assert tables, "no tenant table found"
    await set_scope(app_rw, org=ORG_A, user=USERS[ORG_A])
    for table in sorted(tables):
        rows = await app_rw.fetch(f"SELECT DISTINCT organization_id FROM app.{table}")  # noqa: S608
        # The global reference rows (no organisation, DATABASE_DESIGN.md §4.4, ADR 0057) are shared
        # by design; every row that belongs to an organisation is A's.
        shared = {None} if table in GLOBAL_ROW_POLICIES else set()
        assert {row[0] for row in rows} - shared == {ORG_A}, table


async def test_sql_platform_context_reads_no_tenant_table(app_rw: asyncpg.Connection):
    """`central_supervisor` and `platform_operator` act in this context: no content at all."""
    for org in (None, ORG_A):
        await set_scope(app_rw, org=org, user=USERS[ORG_A], platform=True)
        for table in sorted(await tenant_tables(app_rw)):
            # Only rows that belong to an organisation are content: the global reference rules of
            # `publication_policy` (organization_id IS NULL, ADR 0057) are not.
            count = await app_rw.fetchval(
                f"SELECT count(*) FROM app.{table}"  # noqa: S608
                " WHERE organization_id IS NOT NULL"
            )
            assert count == 0, table


# --- API -------------------------------------------------------------------------------------


class _StubVerifier(TokenVerifier):
    """Token `sub-<name>` (signatures are tested in tests/unit/core/test_tokens.py)."""

    def __init__(self) -> None:
        settings = TokenSettings("https://issuer", "kimoko-api", "http://jwks", 300, frozenset())
        super().__init__(settings, httpx.AsyncClient())

    async def verify(self, token: str) -> VerifiedToken:
        if not token.startswith("sub-"):
            raise KimokoError(ErrorCode.UNAUTHENTICATED)
        return VerifiedToken(token, f"{token}@example.org", "Membre fictif", "fr", mfa=True)


async def _seed_other_organization(pg: KimokoPostgres) -> None:
    """Organisation B with a member and a row of `processing_register`, committed."""
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute(
                "INSERT INTO app.organization (id, slug, name, hosting_country)"
                " VALUES ($1, 'inv5-b', 'Organisation B', 'CD')",
                OTHER_ORG,
            )
            await set_scope(conn, org=OTHER_ORG)
            await conn.execute(
                "INSERT INTO app.processing_register"
                " (id, organization_id, name, purpose, legal_basis, data_categories, retention)"
                " VALUES ($1, $2, 'Comptes', 'Gestion des comptes', 'Intérêt légitime',"
                " ARRAY['identité'], '3 ans')",
                REGISTER_B,
                OTHER_ORG,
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
    app = build_app(engine, verifier=_StubVerifier())
    app_sessions = session_factory(engine)

    # Test route: the organisation rows seen through the application's context and RLS.
    @app.get(f"{PREFIX}/test/registers")
    async def registers(
        ctx: Annotated[TenantContext, Depends(organization_context)],
    ) -> list[str]:
        async with UnitOfWork(app_sessions, ctx.db_scope()) as uow:
            rows = await uow.session.execute(
                text("SELECT organization_id FROM app.processing_register")
            )
            return sorted({str(row[0]) for row in rows})

    await _seed_other_organization(pg)
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
    finally:
        await engine.dispose()


async def _get(client: httpx.AsyncClient, org: UUID) -> httpx.Response:
    return await client.get(
        f"{PREFIX}/test/registers",
        headers={"Authorization": "Bearer sub-alice", ORGANIZATION_HEADER: str(org)},
    )


async def test_api_other_organization_is_not_found_like_an_unknown_one(
    client: httpx.AsyncClient, main_org: UUID
):
    own = await _get(client, main_org)
    assert own.status_code == 200
    assert str(OTHER_ORG) not in own.text
    other = await _get(client, OTHER_ORG)
    unknown = await _get(client, UNKNOWN_ORG)
    assert other.status_code == unknown.status_code == 404
    volatile = {"request_id", "instance"}
    assert {k: v for k, v in other.json().items() if k not in volatile} == {
        k: v for k, v in unknown.json().items() if k not in volatile
    }
    assert str(REGISTER_B) not in other.text


async def test_api_organization_of_b_is_not_found_for_a_member_of_a(
    client: httpx.AsyncClient, main_org: UUID
):
    """`GET /organizations/{B}` (E1.5b) asked by a member of A only: 404, whatever the header."""
    auth = {"Authorization": "Bearer sub-alice"}
    own = await client.get(
        f"{PREFIX}/organizations/{main_org}", headers={**auth, ORGANIZATION_HEADER: str(main_org)}
    )
    assert own.status_code == 200
    for header in (OTHER_ORG, main_org):
        response = await client.get(
            f"{PREFIX}/organizations/{OTHER_ORG}",
            headers={**auth, ORGANIZATION_HEADER: str(header)},
        )
        assert response.status_code == 404
        assert "inv5-b" not in response.text
