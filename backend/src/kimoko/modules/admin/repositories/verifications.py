"""Table `audit_verification` (E2.2b): reports of journal chain verifications.

Read and written in the scope of the verified chain (organisation, or platform for `platform`),
under RLS; a completed report is final (`trg_audit_verification_final`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core.audit import ChainVerification, chain_id_for

SCHEDULED: Final = "scheduled"
ON_DEMAND: Final = "on_demand"
PENDING: Final = "pending"
COMPLETED: Final = "completed"


@dataclass(frozen=True, slots=True)
class VerificationRecord:
    id: UUID
    organization_id: UUID | None
    chain_id: str
    kind: str
    requested_by: UUID | None
    requested_at: datetime
    state: str
    completed_at: datetime | None
    result: str | None
    entries_checked: int | None
    last_seq: int | None
    broken_seq: int | None
    reason: str | None


_INSERT = text(
    "INSERT INTO app.audit_verification"
    " (id, organization_id, chain_id, kind, requested_by, requested_at)"
    " VALUES (:id, :organization_id, :chain_id, :kind, :requested_by, :requested_at)"
    " RETURNING id, organization_id, chain_id, kind, requested_by, requested_at, state,"
    " completed_at, result, entries_checked, last_seq, broken_seq, reason"
)
# The chain is in the WHERE clause: a report of another chain of the same scope is not found.
_COMPLETE = text(
    "UPDATE app.audit_verification SET state = 'completed', completed_at = :completed_at,"
    " result = :result, entries_checked = :entries_checked, last_seq = :last_seq,"
    " broken_seq = :broken_seq, reason = :reason"
    " WHERE id = :id AND chain_id = :chain_id AND state = 'pending'"
    " RETURNING id, organization_id, chain_id, kind, requested_by, requested_at, state,"
    " completed_at, result, entries_checked, last_seq, broken_seq, reason"
)
_GET = text(
    "SELECT id, organization_id, chain_id, kind, requested_by, requested_at, state,"
    " completed_at, result, entries_checked, last_seq, broken_seq, reason"
    " FROM app.audit_verification WHERE id = :id AND chain_id = :chain_id"
)


async def create(
    session: AsyncSession,
    *,
    verification_id: UUID,
    organization_id: UUID | None,
    kind: str,
    requested_by: UUID | None,
    requested_at: datetime,
) -> VerificationRecord:
    row = (
        await session.execute(
            _INSERT,
            {
                "id": verification_id,
                "organization_id": organization_id,
                "chain_id": chain_id_for(organization_id),
                "kind": kind,
                "requested_by": requested_by,
                "requested_at": requested_at,
            },
        )
    ).one()
    return _record(row)


async def complete(
    session: AsyncSession,
    verification_id: UUID,
    result: ChainVerification,
    completed_at: datetime,
) -> VerificationRecord | None:
    """Record the result of a pending report; None if it is unknown here or already completed."""
    row = (
        await session.execute(
            _COMPLETE,
            {
                "id": verification_id,
                "chain_id": result.chain_id,
                "completed_at": completed_at,
                "result": "valid" if result.valid else "broken",
                "entries_checked": result.entries_checked,
                "last_seq": result.last_seq,
                "broken_seq": result.broken_seq,
                "reason": None if result.reason is None else result.reason.value,
            },
        )
    ).one_or_none()
    return None if row is None else _record(row)


async def get(
    session: AsyncSession, verification_id: UUID, organization_id: UUID | None
) -> VerificationRecord | None:
    params = {"id": verification_id, "chain_id": chain_id_for(organization_id)}
    row = (await session.execute(_GET, params)).one_or_none()
    return None if row is None else _record(row)


# Any: rows of a `text()` query are untyped.
def _record(row: Row[Any]) -> VerificationRecord:
    return VerificationRecord(
        id=row.id,
        organization_id=row.organization_id,
        chain_id=row.chain_id,
        kind=row.kind,
        requested_by=row.requested_by,
        requested_at=row.requested_at,
        state=row.state,
        completed_at=row.completed_at,
        result=row.result,
        entries_checked=row.entries_checked,
        last_seq=row.last_seq,
        broken_seq=row.broken_seq,
        reason=row.reason,
    )
