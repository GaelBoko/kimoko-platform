"""Table `processing_register` (DATABASE_DESIGN.md §6; E13.5a, ADR 0096).

Read and written in the scope of the organisation, under RLS (INV-5). A transaction that replaces
the register first takes an advisory lock of the organisation, so two replacements never mix.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.admin.domain.processing_register import Activity

__all__ = ["ActivityRow", "delete", "insert", "list_all", "lock", "update"]


@dataclass(frozen=True, slots=True)
class ActivityRow:
    id: UUID
    activity: Activity
    updated_at: datetime
    updated_by: UUID | None


_LOCK = text("SELECT pg_advisory_xact_lock(hashtext('processing_register:' || :org))")
_LIST = text(
    "SELECT id, name, purpose, legal_basis, data_categories, retention, updated_at, updated_by"
    " FROM app.processing_register WHERE organization_id = :org ORDER BY name"
)
_INSERT = text(
    "INSERT INTO app.processing_register (id, organization_id, name, purpose, legal_basis,"
    " data_categories, retention, updated_at, updated_by)"
    " VALUES (:id, :org, :name, :purpose, :legal_basis, :data_categories, :retention,"
    " :updated_at, :updated_by)"
)
_UPDATE = text(
    "UPDATE app.processing_register SET purpose = :purpose, legal_basis = :legal_basis,"
    " data_categories = :data_categories, retention = :retention, updated_at = :updated_at,"
    " updated_by = :updated_by WHERE organization_id = :org AND name = :name"
)
_DELETE = text("DELETE FROM app.processing_register WHERE organization_id = :org AND name = :name")


async def lock(session: AsyncSession, organization_id: UUID) -> None:
    await session.execute(_LOCK, {"org": str(organization_id)})


async def list_all(session: AsyncSession, organization_id: UUID) -> list[ActivityRow]:
    result = await session.execute(_LIST, {"org": organization_id})
    return [
        ActivityRow(
            id=row.id,
            activity=Activity(
                name=row.name,
                purpose=row.purpose,
                legal_basis=row.legal_basis,
                data_categories=tuple(row.data_categories),
                retention=row.retention,
            ),
            updated_at=row.updated_at,
            updated_by=row.updated_by,
        )
        for row in result
    ]


async def insert(
    session: AsyncSession,
    organization_id: UUID,
    row_id: UUID,
    activity: Activity,
    *,
    at: datetime,
    by: UUID | None,
) -> None:
    await session.execute(
        _INSERT,
        {"id": row_id, "org": organization_id, "updated_at": at, "updated_by": by}
        | _values(activity),
    )


async def update(
    session: AsyncSession,
    organization_id: UUID,
    activity: Activity,
    *,
    at: datetime,
    by: UUID | None,
) -> None:
    await session.execute(
        _UPDATE, {"org": organization_id, "updated_at": at, "updated_by": by} | _values(activity)
    )


async def delete(session: AsyncSession, organization_id: UUID, name: str) -> None:
    await session.execute(_DELETE, {"org": organization_id, "name": name})


def _values(activity: Activity) -> dict[str, object]:
    return {
        "name": activity.name,
        "purpose": activity.purpose,
        "legal_basis": activity.legal_basis,
        "data_categories": list(activity.data_categories),
        "retention": activity.retention,
    }
