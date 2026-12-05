"""Organisation DEK on the real database (E3.3a; H-32, ADR 0021)."""

from __future__ import annotations

import asyncio
import os
from uuid import UUID

import asyncpg
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.storage.providers.local_keys import LocalKeyProvider
from kimoko.modules.storage.services.organization_keys import OrganizationKeys
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import set_scope

pytestmark = pytest.mark.docker

ORG = UUID("0193a1b2-0000-7000-8000-000000000f51")
OTHER = UUID("0193a1b2-0000-7000-8000-000000000f52")


@pytest.fixture
async def keys(kimoko_postgres_at_head: KimokoPostgres) -> OrganizationKeys:
    owner = await owner_connection(kimoko_postgres_at_head)
    try:
        for org, slug in ((ORG, "okey-a"), (OTHER, "okey-b")):
            await owner.execute(
                "INSERT INTO app.organization (id, slug, name, hosting_country)"
                " VALUES ($1, $2, $2, 'CG') ON CONFLICT DO NOTHING",
                org,
                slug,
            )
        await owner.execute("TRUNCATE app.organization_key")
    finally:
        await owner.close()
    return OrganizationKeys(LocalKeyProvider(os.urandom(48)))


async def _dek(keys: OrganizationKeys, sessions: async_sessionmaker[AsyncSession], org: UUID):
    async with UnitOfWork(sessions, DbScope.for_organization(org, None)) as uow:
        return await keys.dek(uow, org)


async def _run_scoped(conn: asyncpg.Connection, sql: str) -> None:
    async with conn.transaction():
        await set_scope(conn, org=ORG)
        await conn.execute(sql)


async def test_the_key_is_created_once_and_stays_the_same(
    keys: OrganizationKeys, sessions: async_sessionmaker[AsyncSession]
):
    first = await _dek(keys, sessions, ORG)
    assert len(first) == 32
    assert await _dek(keys, sessions, ORG) == first
    assert await _dek(keys, sessions, OTHER) != first


async def test_concurrent_first_uses_agree_on_one_key(
    keys: OrganizationKeys, sessions: async_sessionmaker[AsyncSession]
):
    results = await asyncio.gather(*(_dek(keys, sessions, ORG) for _ in range(8)))
    assert len(set(results)) == 1


async def test_the_stored_key_is_wrapped_and_never_modified(
    keys: OrganizationKeys,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
):
    dek = await _dek(keys, sessions, ORG)
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    try:
        async with conn.transaction():
            await set_scope(conn, org=ORG)
            wrapped = await conn.fetchval("SELECT wrapped_dek FROM app.organization_key")
        assert dek not in bytes(wrapped)
        for sql in (
            "UPDATE app.organization_key SET kek_ref = 'x'",
            "DELETE FROM app.organization_key",
        ):
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await _run_scoped(conn, sql)
        async with conn.transaction():
            await set_scope(conn, org=OTHER)
            assert await conn.fetchval("SELECT count(*) FROM app.organization_key") == 0
    finally:
        await conn.close()
