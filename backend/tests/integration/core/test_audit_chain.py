"""Verification of the stored journal chains (E2.2a; INV-6, criterion ⛔ of E2).

Tampering is simulated as the E2 demonstration does: `app_owner` lifts the append-only trigger
inside one transaction, alters a row, then restores the trigger. `verify_chain` must name the
altered `seq`. Read as `app_rw`, one chain per scope (DATABASE_DESIGN.md §4.5).
"""

from __future__ import annotations

import asyncio
import json
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from typer.testing import CliRunner

from kimoko import cli
from kimoko.core import audit
from kimoko.core.audit import (
    AuditActor,
    AuditChainVerifier,
    AuditLog,
    AuditOperation,
    ChainBreak,
)
from kimoko.core.db import DbScope, UnitOfWork
from tests.fixtures.audit import journal
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

ORG = UUID("0193a1b2-0000-7000-8000-0000000009b1")
OTHER_ORG = UUID("0193a1b2-0000-7000-8000-0000000009b2")
USER = UUID("0193a1b2-0000-7000-8000-0000000009b3")
MEMBERSHIP = UUID("0193a1b2-0000-7000-8000-0000000009b4")
VERIFIED = AuditOperation.AUDIT_CHAIN_VERIFIED.value


@pytest.fixture
async def orgs(kimoko_postgres_at_head: KimokoPostgres, sessions: object) -> tuple[UUID, UUID]:
    """Two organisations and a user; `sessions` (identity fixtures) cleans up afterwards."""
    conn = await owner_connection(kimoko_postgres_at_head)
    try:
        await conn.execute(
            "INSERT INTO app.organization (id, slug, name, hosting_country)"
            " VALUES ($1, 'chaine-a', 'Organisation A', 'CG'),"
            " ($2, 'chaine-b', 'Organisation B', 'CG')",
            ORG,
            OTHER_ORG,
        )
        await conn.execute(
            "INSERT INTO app.app_user (id, keycloak_sub, display_name, email)"
            " VALUES ($1, 'sub-chaine', 'Membre fictif', 'chaine@example.org')",
            USER,
        )
    finally:
        await conn.close()
    return ORG, OTHER_ORG


async def _fill(
    sessions: async_sessionmaker[AsyncSession], organization_id: UUID | None, count: int
) -> None:
    log = AuditLog()
    for n in range(count):
        if organization_id is None:
            scope, actor = DbScope.for_platform(), AuditActor.system_actor("system:test")
        else:
            scope = DbScope.for_organization(organization_id, USER)
            actor = AuditActor.user(USER, ["org_admin"])
        async with UnitOfWork(sessions, scope) as uow:
            await log.append(
                uow, actor, AuditOperation.ROLE_GRANTED, "membership", MEMBERSHIP, {"n": n}
            )


async def _tamper(pg: KimokoPostgres, organization_id: UUID, statement: str) -> None:
    """What only the table owner can do, and only by lifting the trigger (INV-6)."""
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("ALTER TABLE app.audit_log DISABLE TRIGGER trg_a_append_only")
            await conn.execute(
                "SELECT set_config('app.current_org_id', $1, true)", str(organization_id)
            )
            await conn.execute(statement)
            await conn.execute("ALTER TABLE app.audit_log ENABLE TRIGGER trg_a_append_only")
    finally:
        await conn.close()


async def _last_entry(pg: KimokoPostgres, organization_id: UUID) -> tuple[int, str, str, dict]:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute(
                "SELECT set_config('app.current_org_id', $1, true)", str(organization_id)
            )
            row = await conn.fetchrow(
                "SELECT seq, operation, actor_system, details::text AS details"
                " FROM app.audit_log ORDER BY seq DESC LIMIT 1"
            )
    finally:
        await conn.close()
    return row["seq"], row["operation"], row["actor_system"], json.loads(row["details"])


async def test_a_valid_chain_is_verified_and_the_verification_journalled(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    orgs: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(audit, "_BATCH", 2)  # several batches: keyset reading
    await _fill(sessions, ORG, 5)
    result = await AuditChainVerifier(sessions).verify(ORG)
    assert result.valid
    assert (result.chain_id, result.entries_checked, result.last_seq) == (f"org:{ORG}", 5, 5)

    entries = await journal(kimoko_postgres_at_head, ORG)  # still a valid chain
    last = entries[-1]
    assert (last.seq, last.operation, last.actor_system, last.actor_id) == (
        6,
        VERIFIED,
        "system:audit-verify",
        None,
    )
    assert (last.object_type, last.object_id) == ("audit_log", None)
    assert last.details == {"result": "valid", "entries_checked": 5, "last_seq": 5}

    again = await AuditChainVerifier(sessions).verify(ORG)
    assert (again.valid, again.entries_checked) == (True, 6)


async def test_an_altered_entry_is_detected_at_its_seq(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    orgs: tuple[UUID, UUID],
):
    """⛔ E2: any manual change of an entry is detected by `verify_chain`, at the right `seq`."""
    await _fill(sessions, ORG, 5)
    await _tamper(
        kimoko_postgres_at_head,
        ORG,
        "UPDATE app.audit_log SET details = '{\"n\": 99}'::jsonb WHERE seq = 3",
    )
    result = await AuditChainVerifier(sessions).verify(ORG)
    assert not result.valid
    assert (result.broken_seq, result.reason, result.entries_checked) == (
        3,
        ChainBreak.ENTRY_HASH_MISMATCH,
        2,
    )
    # The broken verification is journalled too, after the last entry.
    assert await _last_entry(kimoko_postgres_at_head, ORG) == (
        6,
        VERIFIED,
        "system:audit-verify",
        {
            "result": "broken",
            "entries_checked": 2,
            "last_seq": 2,
            "broken_seq": 3,
            "reason": "entry_hash_mismatch",
        },
    )


async def test_an_altered_timestamp_is_detected(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    orgs: tuple[UUID, UUID],
):
    await _fill(sessions, ORG, 4)
    await _tamper(
        kimoko_postgres_at_head,
        ORG,
        "UPDATE app.audit_log SET occurred_at = occurred_at - interval '1 day' WHERE seq = 4",
    )
    result = await AuditChainVerifier(sessions).verify(ORG)
    assert (result.broken_seq, result.reason) == (4, ChainBreak.ENTRY_HASH_MISMATCH)


async def test_a_deleted_entry_is_a_gap_at_its_seq(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    orgs: tuple[UUID, UUID],
):
    await _fill(sessions, ORG, 5)
    await _tamper(kimoko_postgres_at_head, ORG, "DELETE FROM app.audit_log WHERE seq = 2")
    result = await AuditChainVerifier(sessions).verify(ORG)
    assert (result.broken_seq, result.reason) == (2, ChainBreak.SEQ_GAP)


async def test_each_organisation_verifies_only_its_chain(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    orgs: tuple[UUID, UUID],
):
    await _fill(sessions, ORG, 3)
    await _fill(sessions, OTHER_ORG, 3)
    await _tamper(
        kimoko_postgres_at_head,
        OTHER_ORG,
        "UPDATE app.audit_log SET actor_role = 'author' WHERE seq = 1",
    )
    verifier = AuditChainVerifier(sessions)
    assert (await verifier.verify(ORG)).valid
    other = await verifier.verify(OTHER_ORG)
    assert (other.broken_seq, other.reason) == (1, ChainBreak.ENTRY_HASH_MISMATCH)


async def test_the_platform_chain_is_verified_in_the_platform_scope(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    orgs: tuple[UUID, UUID],
):
    await _fill(sessions, None, 3)
    await _fill(sessions, ORG, 2)
    result = await AuditChainVerifier(sessions).verify(None)
    assert (result.valid, result.chain_id, result.entries_checked) == (True, "platform", 3)
    entries = await journal(kimoko_postgres_at_head, None)
    assert [e.operation for e in entries][-1] == VERIFIED


# --- `kimoko audit verify` -------------------------------------------------------------------


@pytest.fixture
def cli_env(kimoko_postgres_at_head: KimokoPostgres, monkeypatch: pytest.MonkeyPatch) -> None:
    pg = kimoko_postgres_at_head
    monkeypatch.setattr(cli, "configure_logging", lambda *a, **k: None)
    monkeypatch.setattr(cli, "configure_tracing", lambda *a, **k: None)
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", "test")
    monkeypatch.setenv(
        "PRIVATE_DATABASE_URL", f"postgresql://app_rw@{pg.host}:{pg.port}/kimoko_private"
    )
    monkeypatch.setenv("PRIVATE_DATABASE_PASSWORD_FILE", str(pg.password_files["app_rw"]))


async def _cli(*arguments: str) -> int:
    result = await asyncio.to_thread(CliRunner().invoke, cli.app, ["audit", "verify", *arguments])
    return result.exit_code


async def test_the_command_exits_zero_on_valid_chains_and_one_on_a_broken_chain(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    orgs: tuple[UUID, UUID],
    cli_env: None,
):
    await _fill(sessions, ORG, 3)
    await _fill(sessions, None, 1)
    assert await _cli("--org", "chaine-a") == 0
    assert await _cli("--org", "chaine-a", "--org", "chaine-b", "--platform") == 0
    assert await _cli("--all") == 0

    await _tamper(
        kimoko_postgres_at_head,
        ORG,
        "UPDATE app.audit_log SET operation = 'ROLE_REVOKED' WHERE seq = 2",
    )
    assert await _cli("--org", "chaine-b") == 0
    assert await _cli("--org", "chaine-a") == 1
    assert await _cli("--all") == 1
    _, operation, _, details = await _last_entry(kimoko_postgres_at_head, ORG)
    assert (operation, details["broken_seq"], details["reason"]) == (
        VERIFIED,
        2,
        "entry_hash_mismatch",
    )


@pytest.mark.parametrize(
    "arguments",
    [(), ("--all", "--platform"), ("--all", "--org", "chaine-a"), ("--org", "inconnue")],
)
async def test_the_command_refuses_a_bad_selection(
    orgs: tuple[UUID, UUID], cli_env: None, arguments: tuple[str, ...]
):
    assert await _cli(*arguments) == 2
