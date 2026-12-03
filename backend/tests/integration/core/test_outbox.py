"""Transactional outbox on the real database, role `app_rw` (E2.3a; ARCH-04, DB-03, DB-21).

Same transaction as the operation (no event for a rolled-back one), wake-up notification at
COMMIT, tracking columns only updatable, pending events never deleted, `processed_event` keyed by
`(event_id, handler_name)`.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

import asyncpg
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import correlation
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.events import DomainEvent, InvalidEventError, Outbox
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

ORG = UUID("0193a1b2-0000-7000-8000-000000000da1")
USER = UUID("0193a1b2-0000-7000-8000-000000000da2")
MEMBERSHIP = UUID("0193a1b2-0000-7000-8000-000000000da3")
outbox = Outbox()
admin = AuditActor.user(USER, ["org_admin"])


@dataclass(frozen=True, kw_only=True, slots=True)
class OutboxSampleGranted(DomainEvent):
    event_type: ClassVar[str] = "OutboxSampleGranted"
    aggregate_type: ClassVar[str] = "membership"
    aggregate_field: ClassVar[str] = "membership_id"

    membership_id: UUID
    role: str


SAMPLE = OutboxSampleGranted(membership_id=MEMBERSHIP, role="author")


@pytest.fixture
async def org(kimoko_postgres_at_head: KimokoPostgres, sessions: object) -> UUID:
    conn = await owner_connection(kimoko_postgres_at_head)
    try:
        await conn.execute(
            "INSERT INTO app.organization (id, slug, name, hosting_country)"
            " VALUES ($1, 'outbox-a', 'Organisation A', 'CG')",
            ORG,
        )
        await conn.execute(
            "INSERT INTO app.app_user (id, keycloak_sub, display_name, email)"
            " VALUES ($1, 'sub-outbox', 'Membre fictif', 'outbox@example.org')",
            USER,
        )
    finally:
        await conn.close()
    return ORG


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    try:
        yield conn
    finally:
        await conn.close()


async def _events(conn: asyncpg.Connection) -> list[asyncpg.Record]:
    return await conn.fetch("SELECT * FROM app.outbox_event ORDER BY occurred_at, id")


async def test_an_event_is_written_with_its_operation(
    sessions: async_sessionmaker[AsyncSession], org: UUID, app_rw: asyncpg.Connection
):
    token = correlation.bind_request_id("req_outbox_test")
    try:
        async with UnitOfWork(sessions, DbScope.for_organization(org, USER)) as uow:
            await AuditLog().append(
                uow, admin, AuditOperation.ROLE_GRANTED, "membership", MEMBERSHIP
            )
            event_id = await outbox.add(uow, admin, SAMPLE)
    finally:
        correlation.reset_request_id(token)
    [row] = await _events(app_rw)
    assert row["id"] == event_id
    assert (row["organization_id"], row["actor_id"], row["actor_system"]) == (org, USER, None)
    assert (row["event_type"], row["event_version"]) == ("OutboxSampleGranted", 1)
    assert (row["aggregate_type"], row["aggregate_id"]) == ("membership", MEMBERSHIP)
    assert json.loads(row["payload"]) == {"membership_id": str(MEMBERSHIP), "role": "author"}
    assert row["correlation_id"] == "req_outbox_test"
    assert (row["dispatched_at"], row["attempts"], row["last_error"]) == (None, 0, None)


async def test_a_rolled_back_operation_leaves_no_event(
    sessions: async_sessionmaker[AsyncSession], org: UUID, app_rw: asyncpg.Connection
):
    async def failing_operation() -> None:
        async with UnitOfWork(sessions, DbScope.for_organization(org, USER)) as uow:
            await outbox.add(uow, admin, SAMPLE)
            raise RuntimeError("operation failed")

    with pytest.raises(RuntimeError, match="operation failed"):
        await failing_operation()
    assert await _events(app_rw) == []


async def test_a_platform_event_has_no_organisation(
    sessions: async_sessionmaker[AsyncSession], org: UUID, app_rw: asyncpg.Connection
):
    async with UnitOfWork(sessions, DbScope.for_platform()) as uow:
        await outbox.add(uow, AuditActor.system_actor("system:test"), SAMPLE)
    [row] = await _events(app_rw)
    assert (row["organization_id"], row["actor_id"], row["actor_system"]) == (
        None,
        None,
        "system:test",
    )


async def test_the_personal_scope_and_another_actor_are_refused(
    sessions: async_sessionmaker[AsyncSession], org: UUID
):
    with pytest.raises(InvalidEventError, match="personal scope"):
        async with UnitOfWork(sessions, DbScope.for_user(USER)) as uow:
            await outbox.add(uow, admin, SAMPLE)
    other = AuditActor.user(MEMBERSHIP, ["org_admin"])
    with pytest.raises(InvalidEventError, match="not the user"):
        async with UnitOfWork(sessions, DbScope.for_organization(org, USER)) as uow:
            await outbox.add(uow, other, SAMPLE)


async def test_the_dispatcher_is_woken_at_commit_only(
    sessions: async_sessionmaker[AsyncSession], org: UUID, app_rw: asyncpg.Connection
):
    received: asyncio.Queue[str] = asyncio.Queue()
    await app_rw.add_listener(
        "outbox", lambda *args: received.put_nowait(args[2])
    )  # (conn, pid, channel, payload)
    async with UnitOfWork(sessions, DbScope.for_organization(org, USER)) as uow:
        await outbox.add(uow, admin, SAMPLE)
        await outbox.add(uow, admin, SAMPLE)
        await asyncio.sleep(0.2)
        assert received.empty()  # NOTIFY is delivered at COMMIT
    assert await asyncio.wait_for(received.get(), timeout=5) == "outbox"
    await asyncio.sleep(0.2)
    assert received.empty()  # identical notifications of a transaction are folded into one


async def test_app_rw_updates_tracking_columns_only(
    sessions: async_sessionmaker[AsyncSession], org: UUID, app_rw: asyncpg.Connection
):
    async with UnitOfWork(sessions, DbScope.for_organization(org, USER)) as uow:
        event_id = await outbox.add(uow, admin, SAMPLE)
    await app_rw.execute(
        "UPDATE app.outbox_event SET attempts = attempts + 1, last_error = 'TimeoutError'"
        " WHERE id = $1",
        event_id,
    )
    for column in ("payload = '{}'::jsonb", "event_type = 'Other'", "organization_id = NULL"):
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await app_rw.execute(
                f"UPDATE app.outbox_event SET {column} WHERE id = $1",  # noqa: S608
                event_id,
            )


async def test_a_pending_event_is_never_deleted(
    sessions: async_sessionmaker[AsyncSession], org: UUID, app_rw: asyncpg.Connection
):
    """DB-21: only dispatched events are purged; a pending one would be lost."""
    async with UnitOfWork(sessions, DbScope.for_organization(org, USER)) as uow:
        event_id = await outbox.add(uow, admin, SAMPLE)
    with pytest.raises(asyncpg.RaiseError, match="outbox_pending"):
        await app_rw.execute("DELETE FROM app.outbox_event WHERE id = $1", event_id)
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await app_rw.execute("TRUNCATE app.outbox_event")
    await app_rw.execute(
        "UPDATE app.outbox_event SET dispatched_at = now() WHERE id = $1", event_id
    )
    assert await app_rw.execute("DELETE FROM app.outbox_event WHERE id = $1", event_id) == (
        "DELETE 1"
    )


async def test_the_outbox_has_no_rls_by_decision(app_rw: asyncpg.Connection):
    """DB-03: the dispatcher serves every organisation; identifiers only."""
    rows = await app_rw.fetch(
        "SELECT relname, relrowsecurity FROM pg_class c"
        " JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'app' AND relname IN ('outbox_event', 'processed_event')"
    )
    assert {row["relname"]: row["relrowsecurity"] for row in rows} == {
        "outbox_event": False,
        "processed_event": False,
    }


async def test_a_handler_records_an_event_once(org: UUID, app_rw: asyncpg.Connection):
    insert = "INSERT INTO app.processed_event (event_id, handler_name) VALUES ($1, $2)"
    await app_rw.execute(insert, MEMBERSHIP, "publication.on_page_archived")
    await app_rw.execute(insert, MEMBERSHIP, "search.on_page_archived")
    with pytest.raises(asyncpg.UniqueViolationError):
        await app_rw.execute(insert, MEMBERSHIP, "publication.on_page_archived")
    with pytest.raises(asyncpg.CheckViolationError):
        await app_rw.execute(insert, USER, "NotAHandler")
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await app_rw.execute("UPDATE app.processed_event SET handler_name = 'a.b'")
