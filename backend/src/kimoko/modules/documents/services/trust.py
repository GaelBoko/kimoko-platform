"""Status and validation of a block (API_SPECIFICATION.md §9.12; E4.5b; R19, H-01, H-35, INV-7).

Also after archiving (API-07): these two evolve without touching the seal. Each change needs a
written reason, is kept in `status_change` and journalled. The AI never validates; `documented_fact`
on content of AI origin needs a source pointing to an archived page.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, ids
from kimoko.core.audit import AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.core.tenancy import ContextKind
from kimoko.modules.documents.repositories import blocks
from kimoko.modules.documents.repositories.blocks import BlockRecord
from kimoko.modules.documents.services.common import (
    journal,
    load_target,
    member,
    read_document,
    read_page,
)
from kimoko.modules.documents.services.sources import block_sources
from kimoko.modules.provenance.api import (
    DECIDED_LEVELS,
    EXAMINER_ROLES,
    INITIAL_LEVEL,
    LEVELS,
    MAX_REASON,
    MIN_REASON,
    STATUSES,
    StatusChange,
    invalid_field,
    roles_allowed,
    trust,
)

__all__ = ["TrustChange", "TrustService", "reset_validation"]

# Reason recorded when the content of an examined block changes (H-35): a code, not a text.
CONTENT_CHANGED = "content_changed"


@dataclass(frozen=True, slots=True)
class TrustChange:
    block: BlockRecord
    status_change_ids: list[UUID]


async def _record(
    uow: UnitOfWork,
    policy: AccessPolicy,
    block_id: UUID,
    field: str,
    old: str,
    new: str,
    reason: str,
) -> UUID:
    """The history entry and the journal, in the transaction of the change (INV-6)."""
    organization_id, user_id = member(policy)
    change_id = ids.new_id()
    await trust.record(
        uow.session,
        change_id=change_id,
        organization_id=organization_id,
        object_type="block",
        object_id=block_id,
        field=field,
        old_value=old,
        new_value=new,
        reason=reason,
        changed_by=user_id,
        changed_at=clock.now(),
    )
    await journal(
        uow, policy, AuditOperation.STATUS_CHANGED, "block", block_id,
        {"field": field, "from": old, "to": new},
    )  # fmt: skip
    return change_id


async def reset_validation(uow: UnitOfWork, policy: AccessPolicy, block: BlockRecord) -> None:
    """A content that changes has no longer been examined (H-35)."""
    if block.validation_level == INITIAL_LEVEL:
        return
    organization_id, _ = member(policy)
    await blocks.set_trust(
        uow.session,
        organization_id,
        block.id,
        {"validation_level": INITIAL_LEVEL, "validated_by": None, "validated_at": None},
    )
    await _record(
        uow, policy, block.id, "validation_level", block.validation_level, INITIAL_LEVEL,
        CONTENT_CHANGED,
    )  # fmt: skip


class TrustService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def change(
        self,
        policy: AccessPolicy,
        block_id: UUID,
        *,
        status: str | None,
        validation_level: str | None,
        reason: str,
        on_commit: CommitHook[TrustChange] | None = None,
    ) -> TrustChange:
        if validation_level is not None and policy.context.kind is ContextKind.SYSTEM:
            raise KimokoError(ErrorCode.AI_CANNOT_VALIDATE)  # INV-7: a person validates
        organization_id, _ = member(policy)
        reason = reason.strip()
        _check_request(status, validation_level, reason)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            page_id = await self._page_of(uow, policy, block_id)
            found = await read_page(uow, policy, page_id)
            document = await read_document(uow, policy, found.document_id, lock=True)
            page = await read_page(uow, policy, page_id, lock=True)
            if page.state == "withdrawn":  # quarantine (H-02)
                raise NotFoundError()
            policy.require(Permission.TRUST_CHANGE, await load_target(uow, document))
            block = await self._block(uow, organization_id, page_id, block_id)
            changed: list[UUID] = []
            if status is not None and status != block.status:
                changed.append(await self._set_status(uow, policy, block, status, reason))
            elif validation_level is None:
                raise invalid_field("status", "UNCHANGED")
            if validation_level is not None:
                changed.append(
                    await self._set_level(
                        uow, policy, block, validation_level, reason, document.author_id
                    )
                )
            result = TrustChange(
                await self._block(uow, organization_id, page_id, block_id), changed
            )
            if on_commit is not None:
                await on_commit(uow, result)
        return result

    async def history(self, policy: AccessPolicy, block_id: UUID) -> list[StatusChange]:
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            page = await read_page(uow, policy, await self._page_of(uow, policy, block_id))
            if page.state == "withdrawn":
                raise NotFoundError()
            return await trust.history(uow.session, organization_id, "block", block_id)

    async def _set_status(
        self,
        uow: UnitOfWork,
        policy: AccessPolicy,
        block: BlockRecord,
        status: str,
        reason: str,
    ) -> UUID:
        organization_id, _ = member(policy)
        if block.validation_level != INITIAL_LEVEL and not policy.holds_role(EXAMINER_ROLES):
            raise KimokoError(ErrorCode.FORBIDDEN_ACTION)  # H-35
        if status == "documented_fact" and block.origin != "human":
            cited = (await block_sources(uow, policy, [block.id]))[block.id]
            if not any(link.source.archived_page is not None for link in cited):
                raise KimokoError(ErrorCode.DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE)  # INV-7
        await blocks.set_trust(uow.session, organization_id, block.id, {"status": status})
        return await _record(uow, policy, block.id, "status", block.status, status, reason)

    async def _set_level(
        self,
        uow: UnitOfWork,
        policy: AccessPolicy,
        block: BlockRecord,
        level: str,
        reason: str,
        author_id: UUID,
    ) -> UUID:
        """The transition must exist for a role the caller exercises (data, DOM-08)."""
        organization_id, user_id = member(policy)
        old = block.validation_level
        allowed = roles_allowed(
            await trust.rules(uow.session, old, level),
            is_author=author_id == user_id,
            sourced=not block.unsourced,
        )
        if not policy.holds_role(allowed):
            raise KimokoError(ErrorCode.VALIDATION_TRANSITION_FORBIDDEN)
        decided = level in DECIDED_LEVELS
        await blocks.set_trust(
            uow.session,
            organization_id,
            block.id,
            {
                "validation_level": level,
                "validated_by": user_id if decided else None,
                "validated_at": clock.now() if decided else None,
            },
        )
        return await _record(uow, policy, block.id, "validation_level", old, level, reason)

    async def _page_of(self, uow: UnitOfWork, policy: AccessPolicy, block_id: UUID) -> UUID:
        organization_id, _ = member(policy)
        page_id = await blocks.page_of(uow.session, organization_id, block_id)
        if page_id is None:
            raise NotFoundError()
        return page_id

    async def _block(
        self, uow: UnitOfWork, organization_id: UUID, page_id: UUID, block_id: UUID
    ) -> BlockRecord:
        records = await blocks.read_many(uow.session, organization_id, page_id)
        found = next((r for r in records if r.id == block_id), None)
        if found is None:
            raise NotFoundError()
        return found


def _check_request(status: str | None, validation_level: str | None, reason: str) -> None:
    if not MIN_REASON <= len(reason) <= MAX_REASON:
        raise invalid_field("reason")
    if status is None and validation_level is None:
        raise invalid_field("status", "REQUIRED")
    if status is not None and status not in STATUSES:
        raise invalid_field("status")
    if validation_level is not None and validation_level not in LEVELS:
        raise invalid_field("validation_level")
