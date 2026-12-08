"""History of the trust of a block, and loss of an examination (R19, H-35, ADR 0025).

Apart from `trust` so that `blocks` and `sources` can use it without an import cycle.
"""

from __future__ import annotations

from uuid import UUID

from kimoko.core import clock, ids
from kimoko.core.audit import AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.repositories import blocks
from kimoko.modules.documents.repositories.blocks import BlockRecord
from kimoko.modules.documents.services.common import journal, member
from kimoko.modules.provenance.api import INITIAL_LEVEL, trust

__all__ = ["CONTENT_CHANGED", "SOURCE_REMOVED", "record_change", "reset_validation"]

# Reasons recorded when an examined block changes (H-35): codes, not texts.
CONTENT_CHANGED = "content_changed"
SOURCE_REMOVED = "source_removed"


async def record_change(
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


async def reset_validation(
    uow: UnitOfWork, policy: AccessPolicy, block: BlockRecord, reason: str
) -> None:
    """What was examined has changed: back to the initial level (H-35)."""
    if block.validation_level == INITIAL_LEVEL:
        return
    organization_id, _ = member(policy)
    await blocks.set_trust(
        uow.session,
        organization_id,
        block.id,
        {"validation_level": INITIAL_LEVEL, "validated_by": None, "validated_at": None},
    )
    await record_change(
        uow, policy, block.id, "validation_level", block.validation_level, INITIAL_LEVEL,
        reason,
    )  # fmt: skip
