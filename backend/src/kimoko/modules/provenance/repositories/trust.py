"""`app.validation_transition_rule` and `app.status_change` (append-only, R19). The only code that
knows these tables. No rights here: the caller checked them on the content."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.provenance.domain.trust import TransitionRule

__all__ = ["StatusChange", "history", "record", "rules"]


@dataclass(frozen=True, slots=True)
class StatusChange:
    id: UUID
    field: str
    old_value: str | None
    new_value: str
    reason: str
    changed_by: UUID
    changed_at: datetime


async def rules(session: AsyncSession, from_level: str, to_level: str) -> list[TransitionRule]:
    rows = await session.execute(
        text(
            "SELECT required_role, requires_source FROM app.validation_transition_rule"
            " WHERE from_level = CAST(:from AS app.validation_level)"
            " AND to_level = CAST(:to AS app.validation_level)"
        ),
        {"from": from_level, "to": to_level},
    )
    return [TransitionRule(*row) for row in rows.all()]


async def record(
    session: AsyncSession,
    *,
    change_id: UUID,
    organization_id: UUID,
    object_type: str,
    object_id: UUID,
    field: str,
    old_value: str,
    new_value: str,
    reason: str,
    changed_by: UUID,
    changed_at: datetime,
) -> None:
    await session.execute(
        text(
            "INSERT INTO app.status_change (id, organization_id, object_type, object_id, field,"
            " old_value, new_value, reason, changed_by, changed_at) VALUES (:id, :org, :type,"
            " :object, :field, :old, :new, :reason, :by, :at)"
        ),
        {
            "id": change_id,
            "org": organization_id,
            "type": object_type,
            "object": object_id,
            "field": field,
            "old": old_value,
            "new": new_value,
            "reason": reason,
            "by": changed_by,
            "at": changed_at,
        },
    )


async def history(
    session: AsyncSession, organization_id: UUID, object_type: str, object_id: UUID
) -> list[StatusChange]:
    """Newest first, 200 at most."""
    rows = await session.execute(
        text(
            "SELECT id, field, old_value, new_value, reason, changed_by, changed_at"
            " FROM app.status_change WHERE organization_id = :org AND object_type = :type"
            " AND object_id = :object ORDER BY changed_at DESC, id DESC LIMIT 200"
        ),
        {"org": organization_id, "type": object_type, "object": object_id},
    )
    return [StatusChange(*row) for row in rows.all()]
