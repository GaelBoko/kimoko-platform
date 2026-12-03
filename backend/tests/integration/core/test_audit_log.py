"""`AuditLog.append` on the real database, role `app_rw` (E2.1b; INV-6, R20).

Same transaction as the operation, one chain per organisation plus `platform`, gap-free `seq`
under concurrency (criterion ⛔ of E2: 1 000 concurrent operations), hashes recomputable from
the stored rows.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import (
    ZERO_HASH,
    AuditActor,
    AuditLog,
    AuditOperation,
    AuditRecord,
    InvalidAuditEntryError,
    entry_hash,
)
from kimoko.core.db import DbScope, UnitOfWork, create_engine, session_factory
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

ORG = UUID("0193a1b2-0000-7000-8000-0000000008a1")
OTHER_ORG = UUID("0193a1b2-0000-7000-8000-0000000008b1")
USER = UUID("0193a1b2-0000-7000-8000-0000000008a2")
MEMBERSHIP = UUID("0193a1b2-0000-7000-8000-0000000008a3")

journal = AuditLog()
author = AuditActor.user(USER, ["author", "visitor"])


@pytest.fixture
async def org(kimoko_postgres_at_head: KimokoPostgres, sessions: object) -> UUID:
    """Two organisations and a user; `sessions` (identity fixtures) cleans up afterwards."""
    conn = await owner_connection(kimoko_postgres_at_head)
    try:
        await conn.execute(
            "INSERT INTO app.organization (id, slug, name, hosting_country)"
            " VALUES ($1, 'journal-a', 'Organisation A', 'CG'),"
            " ($2, 'journal-b', 'Organisation B', 'CG')",
            ORG,
            OTHER_ORG,
        )
        await conn.execute(
            "INSERT INTO app.app_user (id, keycloak_sub, display_name, email)"
            " VALUES ($1, 'sub-journal', 'Membre fictif', 'journal@example.org')",
            USER,
        )
    finally:
        await conn.close()
    return ORG


async def _append(
    sessions: async_sessionmaker[AsyncSession],
    scope: DbScope,
    actor: AuditActor = author,
    operation: AuditOperation = AuditOperation.ROLE_GRANTED,
) -> None:
    async with UnitOfWork(sessions, scope) as uow:
        await journal.append(uow, actor, operation, "membership", MEMBERSHIP, {"role": "author"})


async def _chain(sessions: async_sessionmaker[AsyncSession], scope: DbScope) -> list[object]:
    async with UnitOfWork(sessions, scope) as uow:
        result = await uow.session.execute(
            text(
                "SELECT chain_id, seq, occurred_at, organization_id, actor_id, actor_role,"
                " actor_system, operation, object_type, object_id, details, prev_hash, entry_hash"
                " FROM app.audit_log ORDER BY chain_id, seq"
            )
        )
        return list(result.all())


def _assert_valid_chain(rows: list[object]) -> None:
    """Recompute every hash from the stored columns (what `verify_chain` will do, E2.2)."""
    prev_hash = ZERO_HASH
    for expected_seq, row in enumerate(rows, start=1):
        assert row.seq == expected_seq  # type: ignore[attr-defined]
        assert row.prev_hash == prev_hash  # type: ignore[attr-defined]
        record = AuditRecord(
            **{name: getattr(row, name) for name in AuditRecord.__dataclass_fields__}
        )
        assert row.entry_hash == entry_hash(prev_hash, record)  # type: ignore[attr-defined]
        prev_hash = row.entry_hash  # type: ignore[attr-defined]


async def test_entries_of_an_organisation_are_chained(
    sessions: async_sessionmaker[AsyncSession], org: UUID
):
    scope = DbScope.for_organization(org, USER)
    await _append(sessions, scope)
    await _append(sessions, scope, operation=AuditOperation.ROLE_REVOKED)
    await _append(sessions, DbScope.for_organization(org), AuditActor.system_actor("system:test"))
    rows = await _chain(sessions, scope)
    assert [(r.chain_id, r.seq, r.operation) for r in rows] == [  # type: ignore[attr-defined]
        (f"org:{org}", 1, "ROLE_GRANTED"),
        (f"org:{org}", 2, "ROLE_REVOKED"),
        (f"org:{org}", 3, "ROLE_GRANTED"),
    ]
    first, _, system = rows
    assert (first.actor_id, first.actor_role, first.details) == (  # type: ignore[attr-defined]
        USER,
        "author,visitor",
        {"role": "author"},
    )
    assert (system.actor_id, system.actor_system) == (None, "system:test")  # type: ignore[attr-defined]
    _assert_valid_chain(rows)


async def test_a_rolled_back_operation_leaves_no_entry_and_no_gap(
    sessions: async_sessionmaker[AsyncSession], org: UUID
):
    scope = DbScope.for_organization(org, USER)
    await _append(sessions, scope)

    async def failing_operation() -> None:
        async with UnitOfWork(sessions, scope) as uow:
            await journal.append(uow, author, AuditOperation.ROLE_GRANTED, "membership", None)
            raise RuntimeError("operation failed")

    with pytest.raises(RuntimeError, match="operation failed"):
        await failing_operation()
    await _append(sessions, scope)
    rows = await _chain(sessions, scope)
    assert [r.seq for r in rows] == [1, 2]  # type: ignore[attr-defined]
    _assert_valid_chain(rows)


async def test_each_organisation_and_the_platform_have_their_own_chain(
    sessions: async_sessionmaker[AsyncSession], org: UUID
):
    await _append(sessions, DbScope.for_organization(org, USER))
    await _append(sessions, DbScope.for_organization(OTHER_ORG, USER))
    await _append(
        sessions, DbScope.for_platform(USER), AuditActor.user(USER, ["platform_operator"])
    )
    platform_rows = await _chain(sessions, DbScope.for_platform(USER))
    assert [(r.chain_id, r.seq, r.organization_id) for r in platform_rows] == [  # type: ignore[attr-defined]
        ("platform", 1, None)
    ]
    other_rows = await _chain(sessions, DbScope.for_organization(OTHER_ORG))
    assert [(r.chain_id, r.seq) for r in other_rows] == [(f"org:{OTHER_ORG}", 1)]  # type: ignore[attr-defined]


async def test_no_chain_in_the_personal_scope(
    sessions: async_sessionmaker[AsyncSession], org: UUID
):
    with pytest.raises(InvalidAuditEntryError):
        await _append(sessions, DbScope.for_user(USER))


async def test_the_actor_is_the_user_of_the_transaction(
    sessions: async_sessionmaker[AsyncSession], org: UUID
):
    with pytest.raises(InvalidAuditEntryError):
        await _append(sessions, DbScope.for_organization(org, USER), AuditActor.user(MEMBERSHIP))


@pytest.fixture
async def wide_sessions(
    kimoko_postgres_at_head: KimokoPostgres,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    pg = kimoko_postgres_at_head
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test-audit",
        pool_size=20,
    )
    try:
        yield session_factory(engine)
    finally:
        await engine.dispose()


async def test_a_thousand_concurrent_operations_make_a_gap_free_valid_chain(
    wide_sessions: async_sessionmaker[AsyncSession], org: UUID
):
    """Criterion ⛔ of E2 (ROADMAP.md §4): no hole, no duplicate, every hash valid."""
    scope = DbScope.for_organization(org, USER)
    results = await asyncio.gather(
        *(_append(wide_sessions, scope) for _ in range(1000)), return_exceptions=True
    )
    assert [r for r in results if r is not None] == []
    rows = await _chain(wide_sessions, scope)
    assert len(rows) == 1000
    _assert_valid_chain(rows)
    instants = [r.occurred_at for r in rows]  # type: ignore[attr-defined]
    assert instants == sorted(instants)  # read after the lock: never backwards in a chain
