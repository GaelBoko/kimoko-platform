"""UnitOfWork on a real PostgreSQL 16 (Testcontainers): local scope, commit, rollback, errors."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from testcontainers.postgres import PostgresContainer

from kimoko.core import ids
from kimoko.core.db import DbScope, UnitOfWork, create_engine, database_url, session_factory
from kimoko.core.errors import ErrorCode, KimokoError

pytestmark = pytest.mark.docker

# Same image as infra/compose/docker-compose.yml.
POSTGRES_IMAGE = (
    "postgres:16@sha256:ce81150802644ddfac1db4da9e63be6f2a3818aa6ee98a7a28838aeea65dc37a"
)
ORG_A = UUID("0193a1b2-0000-7000-8000-00000000000a")
USER = UUID("0193a1b2-0000-7000-8000-000000000001")

SETUP = (
    "CREATE TABLE note (id uuid PRIMARY KEY, organization_id uuid NOT NULL)",
    "CREATE FUNCTION refuse_sealed() RETURNS trigger LANGUAGE plpgsql AS $$"
    " BEGIN RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'page_sealed'; END $$",
    "CREATE FUNCTION refuse_append_only() RETURNS trigger LANGUAGE plpgsql AS $$"
    " BEGIN RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'append_only'; END $$",
    "CREATE TABLE sealed (id int)",
    "CREATE TRIGGER trg_sealed BEFORE INSERT ON sealed"
    " FOR EACH ROW EXECUTE FUNCTION refuse_sealed()",
    "CREATE TABLE journal (id int)",
    "CREATE TRIGGER trg_journal BEFORE INSERT ON journal"
    " FOR EACH ROW EXECUTE FUNCTION refuse_append_only()",
)


@pytest.fixture(scope="module")
def postgres_url() -> Iterator[tuple[str, SecretStr]]:
    with PostgresContainer(POSTGRES_IMAGE, driver=None) as container:
        url = container.get_connection_url()
        yield url, SecretStr(container.password)


@pytest.fixture
async def engine(postgres_url: tuple[str, SecretStr]) -> AsyncIterator[AsyncEngine]:
    url, password = postgres_url
    engine = create_engine(url, password, application_name="kimoko-test", pool_size=1)
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP SCHEMA public CASCADE")
        await conn.exec_driver_sql("CREATE SCHEMA public")
        for statement in SETUP:
            await conn.exec_driver_sql(statement)
    yield engine
    await engine.dispose()


@pytest.fixture
def sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return session_factory(engine)


async def _settings(session: AsyncSession) -> tuple[str, str, str, str]:
    row = (
        await session.execute(
            text(
                "SELECT current_setting('app.current_org_id', true),"
                " current_setting('app.current_user_id', true),"
                " current_setting('app.platform_scope', true),"
                " current_setting('app.user_scope', true)"
            )
        )
    ).one()
    return (row[0] or "", row[1] or "", row[2] or "", row[3] or "")


async def test_scope_is_transaction_local(sessions: async_sessionmaker[AsyncSession]):
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_A, USER)) as uow:
        assert await _settings(uow.session) == (str(ORG_A), str(USER), "", "")
    # pool_size=1: the same connection is reused and must carry nothing.
    async with sessions() as session:
        assert await _settings(session) == ("", "", "", "")


async def test_platform_scope_has_no_organization(sessions: async_sessionmaker[AsyncSession]):
    async with UnitOfWork(sessions, DbScope.for_platform()) as uow:
        assert await _settings(uow.session) == ("", "", "on", "")


async def test_personal_scope_has_no_organization(sessions: async_sessionmaker[AsyncSession]):
    async with UnitOfWork(sessions, DbScope.for_user(USER)) as uow:
        assert await _settings(uow.session) == ("", str(USER), "", "on")
    async with UnitOfWork(sessions, DbScope.for_user(None)) as uow:
        assert await _settings(uow.session) == ("", "", "", "on")


async def test_commit_and_rollback(sessions: async_sessionmaker[AsyncSession]):
    kept, dropped = ids.new_id(), ids.new_id()
    insert = text("INSERT INTO note (id, organization_id) VALUES (:id, :org)")
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_A)) as uow:
        await uow.session.execute(insert, {"id": kept, "org": ORG_A})

    async def insert_then_fail() -> None:
        async with UnitOfWork(sessions, DbScope.for_organization(ORG_A)) as uow:
            await uow.session.execute(insert, {"id": dropped, "org": ORG_A})
            raise RuntimeError("business failure")

    with pytest.raises(RuntimeError):
        await insert_then_fail()
    async with sessions() as session:
        found = (await session.execute(text("SELECT id FROM note"))).scalars().all()
    assert found == [kept]


async def test_trigger_message_becomes_business_error(
    sessions: async_sessionmaker[AsyncSession],
):
    with pytest.raises(KimokoError) as excinfo:
        async with UnitOfWork(sessions, DbScope.for_organization(ORG_A)) as uow:
            await uow.session.execute(text("INSERT INTO sealed VALUES (1)"))
    assert excinfo.value.code is ErrorCode.PAGE_SEALED


async def test_unknown_trigger_message_is_internal(sessions: async_sessionmaker[AsyncSession]):
    with pytest.raises(KimokoError) as excinfo:
        async with UnitOfWork(sessions, DbScope.for_organization(ORG_A)) as uow:
            await uow.session.execute(text("INSERT INTO journal VALUES (1)"))
    assert excinfo.value.code is ErrorCode.INTERNAL_ERROR


def test_scope_rules():
    with pytest.raises(ValueError, match="DB-04"):
        DbScope(organization_id=ORG_A, user_id=None, platform=True)
    with pytest.raises(ValueError, match="INV-5"):
        DbScope(organization_id=None, user_id=USER)
    with pytest.raises(ValueError, match="H-25"):
        DbScope(organization_id=ORG_A, user_id=USER, personal=True)
    with pytest.raises(ValueError, match="not both"):
        DbScope(organization_id=None, user_id=USER, platform=True, personal=True)


def test_database_url_uses_asyncpg_and_secret_password():
    url = database_url("postgresql://app_rw@postgres:5432/kimoko_private", SecretStr("pw"))
    assert url.drivername == "postgresql+asyncpg"
    assert url.password == "pw"
    assert "pw" not in repr(url)
    with pytest.raises(ValueError, match="PostgreSQL"):
        database_url("sqlite:///x.db", SecretStr("pw"))
