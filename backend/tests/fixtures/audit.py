"""Reading the business journal in tests: entries of one chain, checked for gaps and hashes.

Read as `app_owner` under the scope of the chain (FORCE RLS applies to the owner too).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

from kimoko.core.audit import ZERO_HASH, AuditRecord, entry_hash
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres


@dataclass(frozen=True, slots=True)
class JournalEntry:
    seq: int
    operation: str
    object_type: str
    object_id: UUID | None
    actor_id: UUID | None
    actor_role: str | None
    actor_system: str | None
    details: dict[str, object]


async def journal(pg: KimokoPostgres, organization_id: UUID | None) -> list[JournalEntry]:
    """Entries of the organisation's chain (`None`: the `platform` chain), in `seq` order, after
    checking that the chain has no gap and that every hash is the recomputed one."""
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            if organization_id is None:
                await conn.execute("SELECT set_config('app.platform_scope', 'on', true)")
            else:
                await conn.execute(
                    "SELECT set_config('app.current_org_id', $1, true)", str(organization_id)
                )
            rows = await conn.fetch(
                "SELECT seq, occurred_at, organization_id, actor_id, actor_role, actor_system,"
                " operation, object_type, object_id, details, prev_hash, entry_hash"
                " FROM app.audit_log ORDER BY seq"
            )
    finally:
        await conn.close()
    entries = []
    prev_hash = ZERO_HASH
    for expected_seq, row in enumerate(rows, start=1):
        details = json.loads(row["details"])
        record = AuditRecord(
            seq=row["seq"],
            occurred_at=row["occurred_at"],
            organization_id=row["organization_id"],
            actor_id=row["actor_id"],
            actor_role=row["actor_role"],
            actor_system=row["actor_system"],
            operation=row["operation"],
            object_type=row["object_type"],
            object_id=row["object_id"],
            details=details,
        )
        assert row["seq"] == expected_seq
        assert row["prev_hash"] == prev_hash
        assert row["entry_hash"] == entry_hash(prev_hash, record)
        prev_hash = row["entry_hash"]
        entries.append(
            JournalEntry(
                seq=row["seq"],
                operation=row["operation"],
                object_type=row["object_type"],
                object_id=row["object_id"],
                actor_id=row["actor_id"],
                actor_role=row["actor_role"],
                actor_system=row["actor_system"],
                details=details,
            )
        )
    return entries


def operations(entries: list[JournalEntry]) -> list[str]:
    return [entry.operation for entry in entries]
