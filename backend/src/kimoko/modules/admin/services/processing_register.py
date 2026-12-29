"""The administrator reads and replaces the processing register of the organisation
(SECURITY_MODEL.md §10; E13.5a, ADR 0096).

`processing_register.manage` is checked first (org_admin, second factor: SEC-01). `replace` locks
the register of the organisation, checks `If-Match` against its current version (`428` without,
`412 VERSION_CONFLICT` otherwise), then applies the difference (insert, update, delete) in one
transaction with the journal. The journal `PROCESSING_REGISTER_UPDATED` carries counts only
(`count`, `added`, `removed`, `changed`): never a name, a purpose nor a category (INV-6). A
replacement that changes nothing writes nothing and keeps the version.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, i18n, ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.core.etag import check_if_match
from kimoko.core.hashing import sha256_hex
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.admin.domain.processing_register import Activity, diff
from kimoko.modules.admin.repositories import processing_register as repository
from kimoko.modules.admin.repositories.processing_register import ActivityRow

__all__ = ["ProcessingRegisterService", "RegisterView"]

MAX_ACTIVITIES = 200


@dataclass(frozen=True, slots=True)
class RegisterView:
    items: Sequence[ActivityRow]
    etag: str


class ProcessingRegisterService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get(self, policy: AccessPolicy) -> RegisterView:
        organization_id, _ = _admin(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            return _view(organization_id, await repository.list_all(uow.session, organization_id))

    async def replace(
        self, policy: AccessPolicy, activities: Sequence[Activity], *, if_match: str | None
    ) -> RegisterView:
        organization_id, user_id = _admin(policy)
        if len(activities) > MAX_ACTIVITIES:
            raise KimokoError(ErrorCode.VALIDATION_ERROR)
        require_distinct_names(activities)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            session = uow.session
            await repository.lock(session, organization_id)
            rows = await repository.list_all(session, organization_id)
            check_if_match(if_match, _view(organization_id, rows).etag)
            changes = diff([row.activity for row in rows], activities)
            if changes.is_empty:
                return _view(organization_id, rows)
            now = clock.now()
            for name in changes.removed:
                await repository.delete(session, organization_id, name)
            for activity in changes.changed:
                await repository.update(session, organization_id, activity, at=now, by=user_id)
            for activity in changes.added:
                await repository.insert(
                    session, organization_id, ids.new_id(), activity, at=now, by=user_id
                )
            await AuditLog().append(
                uow,
                AuditActor.of(policy.context),
                AuditOperation.PROCESSING_REGISTER_UPDATED,
                "processing_register",
                None,
                {
                    "count": len(activities),
                    "added": len(changes.added),
                    "removed": len(changes.removed),
                    "changed": len(changes.changed),
                },
            )
            return _view(organization_id, await repository.list_all(session, organization_id))


def _admin(policy: AccessPolicy) -> tuple[UUID, UUID | None]:
    """The organisation of the context; `403` unless the caller manages the register."""
    organization_id = policy.context.organization_id
    if organization_id is None:
        raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
    policy.require(Permission.PROCESSING_REGISTER_MANAGE)
    return organization_id, policy.context.user_id


def _view(organization_id: UUID, rows: Sequence[ActivityRow]) -> RegisterView:
    return RegisterView(rows, register_etag(organization_id, [(r.id, r.updated_at) for r in rows]))


def require_distinct_names(activities: Sequence[Activity]) -> None:
    seen: set[str] = set()
    for index, activity in enumerate(activities):
        if activity.name in seen:
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR,
                field_errors=(
                    FieldError(
                        f"items.{index}.name", "INVALID", i18n.translate("validation.INVALID")
                    ),
                ),
            )
        seen.add(activity.name)


def register_etag(organization_id: UUID, rows: Sequence[tuple[UUID, datetime]]) -> str:
    """Strong ETag of the whole register: its organisation and the `(id, updated_at)` of rows."""
    parts = [str(organization_id)]
    parts.extend(f"{row_id}:{updated_at.isoformat()}" for row_id, updated_at in sorted(rows))
    return f'"{sha256_hex("|".join(parts).encode())[:32]}"'
