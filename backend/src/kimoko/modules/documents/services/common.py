"""Shared by the services of `documents`: the active member and the rights target of a document."""

from __future__ import annotations

from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.policies import DocumentTarget
from kimoko.modules.documents.repositories import documents
from kimoko.modules.documents.repositories.documents import DocumentRecord


def member(policy: AccessPolicy) -> tuple[UUID, UUID]:
    context = policy.context
    if context.organization_id is None or context.user_id is None:
        raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
    return context.organization_id, context.user_id


async def load_target(uow: UnitOfWork, record: DocumentRecord) -> DocumentTarget:
    return DocumentTarget(
        organization_id=record.organization_id,
        author_id=record.author_id,
        is_institutional=record.is_institutional,
        internal_visibility=record.internal_visibility,
        state=record.state,
        guest_ids=await documents.guest_ids(uow.session, record.id),
    )
