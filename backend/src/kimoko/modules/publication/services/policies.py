"""The check rules an organisation sees and parameterises (E10.4b; API-12, INV-11, ADR 0065).

`policy.manage` (the administrator of the organisation) reads the rules that run for it and sets
the parameters of a global rule. A change is a new version of the organisation's row; the old one
stays. The organisation cannot weaken a rule: no `severity` input, a blocking rule stays active,
a rule that is off stays off. The database guard says the same (`trg_publication_policy_guard`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.publication.domain.policy_settings import (
    require_may_set,
    validate_parameters,
)
from kimoko.modules.publication.repositories import policies
from kimoko.modules.publication.repositories.policies import PolicyRecord

__all__ = ["PolicyService"]


class PolicyService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._audit = AuditLog()

    async def list(self, policy: AccessPolicy) -> list[PolicyRecord]:
        policy.require(Permission.POLICY_MANAGE)
        organization_id = self._organization(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            return await policies.read_policies(uow.session, organization_id)

    async def set(
        self,
        policy: AccessPolicy,
        code: str,
        *,
        parameters: Mapping[str, object],
        is_active: bool | None,
        on_commit: CommitHook[PolicyRecord] | None = None,
    ) -> PolicyRecord:
        """A new version of the organisation's rule: these parameters (they replace the former
        ones), and `is_active` (unchanged if None)."""
        policy.require(Permission.POLICY_MANAGE)
        organization_id = self._organization(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            current = next(
                (r for r in await policies.read_policies(uow.session, organization_id)
                 if r.code == code),
                None,
            )  # fmt: skip
            if current is None:
                raise NotFoundError()
            checked = validate_parameters(code, parameters)
            active = current.rule.is_active if is_active is None else is_active
            require_may_set(current.global_rule, is_active=active)
            rule = replace(
                current.rule,
                severity=current.global_rule.severity,
                rejects_definitively=current.global_rule.rejects_definitively,
                is_active=active,
                parameters=checked,
            )
            row_id, version = await policies.insert_version(
                uow.session, organization_id, current, rule=rule, at=clock.now()
            )
            await self._audit.append(
                uow,
                AuditActor.of(policy.context),
                AuditOperation.POLICY_UPDATED,
                "publication_policy",
                row_id,
                {
                    "code": code,
                    "version": version,
                    "scope": "organization",
                    "is_active": int(active),
                    "parameter_keys": ",".join(sorted(checked)),  # names, never values (DB-17)
                },
            )
            updated = next(
                r for r in await policies.read_policies(uow.session, organization_id)
                if r.code == code
            )  # fmt: skip
            if on_commit is not None:
                await on_commit(uow, updated)
        return updated

    @staticmethod
    def _organization(policy: AccessPolicy) -> UUID:
        organization_id = policy.context.organization_id
        if organization_id is None:
            raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
        return organization_id
