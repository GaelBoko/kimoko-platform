"""`Idempotency-Key` on the real private application and database (E2.5; API_SPECIFICATION §5.1).

A test route stands for a critical action (`required_idempotency_key`): it counts its runs and
stores its response with `IdempotentResponse` inside its transaction. Then the table itself as
`app_rw`: keys readable and writable by their user only, never updated, purged after 7 days.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Annotated
from uuid import UUID

import asyncpg
import httpx
import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, idempotency
from kimoko.core.db import DbScope, UnitOfWork, create_engine
from kimoko.core.idempotency import IdempotencyKeyPurger, IdempotentRequest, IdempotentResponse
from kimoko.main_api import PREFIX, build_app
from kimoko.modules.identity.api import database_sessions, required_idempotency_key
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity.test_me_api import _headers, _StubVerifier, _user_id

pytestmark = pytest.mark.docker

URL = f"{PREFIX}/test/critical"
KEY = "0193a1b2-0000-7000-8000-00000000c0de"


class _Critical:
    """Counts its runs; `barrier` holds concurrent runs until all passed the key lookup."""

    def __init__(self) -> None:
        self.runs = 0
        self.barrier: asyncio.Barrier | None = None

    async def __call__(
        self,
        request: Request,
        key: Annotated[IdempotentRequest, Depends(required_idempotency_key)],
        sessions: Annotated[async_sessionmaker[AsyncSession], Depends(database_sessions)],
    ) -> JSONResponse:
        self.runs += 1
        run = self.runs
        respond = IdempotentResponse(
            key, lambda n: idempotency.render(201, {"run": n}, {"Location": f"/runs/{n}"})
        )
        if self.barrier is not None:
            await self.barrier.wait()
        async with UnitOfWork(sessions, DbScope.for_user(key.user_id)) as uow:
            await respond(uow, run)
        return respond.response(run)


@pytest.fixture
async def critical() -> _Critical:
    return _Critical()


@pytest.fixture
async def client(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    main_org: UUID,
    critical: _Critical,
) -> AsyncIterator[httpx.AsyncClient]:
    pg = kimoko_postgres_at_head
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=4,
    )
    app: FastAPI = build_app(engine, verifier=_StubVerifier())
    app.add_api_route(URL, critical, methods=["POST"])
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
    finally:
        await engine.dispose()


def _with_key(token: str, key: str = KEY) -> dict[str, str]:
    return {**_headers(token), "Idempotency-Key": key}


async def _keys(pg: KimokoPostgres) -> list[asyncpg.Record]:
    """Every key, whoever its user: the owner lifts FORCE RLS in a transaction rolled back."""
    conn = await owner_connection(pg)
    try:
        transaction = conn.transaction()
        await transaction.start()
        await conn.execute("ALTER TABLE app.idempotency_key NO FORCE ROW LEVEL SECURITY")
        rows = await conn.fetch("SELECT * FROM app.idempotency_key ORDER BY created_at")
        await transaction.rollback()
        return rows
    finally:
        await conn.close()


# --- Requests --------------------------------------------------------------------------------


async def test_a_critical_action_without_key_is_428(client: httpx.AsyncClient, critical: _Critical):
    response = await client.post(URL, headers=_headers("sub-ada"))
    assert (response.status_code, response.json()["code"]) == (428, "IDEMPOTENCY_KEY_REQUIRED")
    assert critical.runs == 0


async def test_a_replay_returns_the_first_response_without_running_again(
    client: httpx.AsyncClient, critical: _Critical, kimoko_postgres_at_head: KimokoPostgres
):
    first = await client.post(URL, headers=_with_key("sub-ada"), json={"a": 1})
    again = await client.post(URL, headers=_with_key("sub-ada"), json={"a": 1})

    assert (first.status_code, first.json()) == (201, {"run": 1})
    assert (again.status_code, again.json(), again.headers["location"]) == (
        201,
        {"run": 1},
        "/runs/1",
    )
    assert critical.runs == 1
    [row] = await _keys(kimoko_postgres_at_head)
    assert (row["key"], row["method_path"], row["response_status"]) == (
        KEY,
        "POST /api/v1/test/critical",
        201,
    )


async def test_the_same_key_with_another_body_is_409(
    client: httpx.AsyncClient, critical: _Critical
):
    await client.post(URL, headers=_with_key("sub-ada"), json={"a": 1})
    other = await client.post(URL, headers=_with_key("sub-ada"), json={"a": 2})
    assert (other.status_code, other.json()["code"]) == (409, "IDEMPOTENCY_KEY_REUSED")
    assert critical.runs == 1


async def test_a_key_is_scoped_by_user(client: httpx.AsyncClient, critical: _Critical):
    ada = await client.post(URL, headers=_with_key("sub-ada"))
    ben = await client.post(URL, headers=_with_key("sub-ben"))
    assert (ada.json(), ben.json()) == ({"run": 1}, {"run": 2})


async def test_concurrent_requests_with_one_key_commit_one_action(
    client: httpx.AsyncClient, critical: _Critical, kimoko_postgres_at_head: KimokoPostgres
):
    critical.barrier = asyncio.Barrier(2)  # both pass the lookup before either commits
    first, second = await asyncio.gather(
        client.post(URL, headers=_with_key("sub-ada")),
        client.post(URL, headers=_with_key("sub-ada")),
    )
    assert critical.runs == 2
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()  # the loser rolled back and replayed the winner
    assert len(await _keys(kimoko_postgres_at_head)) == 1


# --- Table, rights and purge (app_rw) ------------------------------------------------------


async def _app_rw(pg: KimokoPostgres) -> asyncpg.Connection:
    return await asyncpg.connect(pg.dsn("app_rw", "kimoko_private"))


async def _scope(conn: asyncpg.Connection, user: UUID | None, *, platform: bool = False) -> None:
    await conn.execute(
        "SELECT set_config('app.current_user_id', $1, true),"
        " set_config('app.platform_scope', $2, true)",
        "" if user is None else str(user),
        "on" if platform else "",
    )


async def _insert(conn: asyncpg.Connection, user: UUID, key: str, age: timedelta) -> None:
    await conn.execute(
        "INSERT INTO app.idempotency_key (user_id, key, method_path, request_hash,"
        " response_status, response_body, created_at)"
        " VALUES ($1, $2, 'POST /x', repeat('a', 64), 200, '{}', $3)",
        user,
        key,
        clock.now() - age,
    )


async def test_a_key_is_read_and_written_by_its_user_only(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    main_org: UUID,
):
    ada, ben = await _user_id(sessions, "sub-ada"), await _user_id(sessions, "sub-ben")
    conn = await _app_rw(kimoko_postgres_at_head)
    try:
        async with conn.transaction():
            await _scope(conn, ada)
            await _insert(conn, ada, "ada-key-1", timedelta(0))
            with pytest.raises(asyncpg.InsufficientPrivilegeError):  # RLS WITH CHECK
                await _insert(conn, ben, "ben-key-1", timedelta(0))
        async with conn.transaction():
            await _scope(conn, ben)
            assert await conn.fetchval("SELECT count(*) FROM app.idempotency_key") == 0
        async with conn.transaction():
            await _scope(conn, ada)
            with pytest.raises(asyncpg.InsufficientPrivilegeError):  # no UPDATE right
                await conn.execute("UPDATE app.idempotency_key SET response_status = 201")
        async with conn.transaction():
            await _scope(conn, ada)  # even its user cannot delete a recent key
            assert await conn.execute("DELETE FROM app.idempotency_key") == "DELETE 0"
    finally:
        await conn.close()


async def test_the_purge_deletes_the_keys_older_than_seven_days_only(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    main_org: UUID,
):
    ada = await _user_id(sessions, "sub-ada")
    conn = await _app_rw(kimoko_postgres_at_head)
    try:
        async with conn.transaction():
            await _scope(conn, ada)
            await _insert(conn, ada, "old-key-1", timedelta(days=8))
            await _insert(conn, ada, "old-key-2", timedelta(days=7, minutes=1))
            await _insert(conn, ada, "recent-key", timedelta(days=6))
        async with conn.transaction():
            await _scope(conn, None, platform=True)
            # The purge scope sees the expired keys only, never a recent one.
            assert await conn.fetchval("SELECT count(*) FROM app.idempotency_key") == 2
    finally:
        await conn.close()

    assert await IdempotencyKeyPurger(sessions, batch=1).purge() == 2  # several batches
    assert [r["key"] for r in await _keys(kimoko_postgres_at_head)] == ["recent-key"]
