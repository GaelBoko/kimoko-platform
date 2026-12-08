"""Guest contributors of a document (API_SPECIFICATION.md §8.4; E4.6; H-08, DOM-05, H-36).

A guest is an active member of the organisation (H-36, ADR 0027): inviting never creates an
account nor a membership. Nobody invites themself: an administrator who reads an archived
document would otherwise give themself its drafts (DOM-12). A revoked guest loses the access at
once, the rights being read in every query.
"""

from __future__ import annotations

import builtins
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.repositories import documents
from kimoko.modules.documents.repositories.documents import DocumentRecord, GuestRecord
from kimoko.modules.documents.services.common import journal, load_target, member, read_document
from kimoko.modules.identity.api import display_names, find_active_member
from kimoko.modules.provenance.api import invalid_field

__all__ = ["GuestService", "GuestView"]


@dataclass(frozen=True, slots=True)
class GuestView:
    record: GuestRecord
    display_name: str


class GuestService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def list(self, policy: AccessPolicy, document_id: UUID) -> builtins.list[GuestView]:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            await self._managed(uow, policy, document_id, lock=False)
            return await self._views(uow, policy, document_id)

    async def invite(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        user_id: UUID | None,
        email: str | None,
        on_commit: CommitHook[GuestView] | None = None,
    ) -> GuestView:
        organization_id, actor_id = member(policy)
        if (user_id is None) == (email is None):
            raise invalid_field("user_id")
        field = "email" if user_id is None else "user_id"
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            document = await self._managed(uow, policy, document_id)
            if document.state == "sealed":
                raise KimokoError(ErrorCode.DOCUMENT_SEALED)
            guest_id = await find_active_member(uow, organization_id, user_id=user_id, email=email)
            if guest_id is None:
                raise invalid_field(field, "UNKNOWN_MEMBER")
            if guest_id == actor_id or guest_id == document.author_id:
                raise invalid_field(field, "CANNOT_INVITE")
            if guest_id in await documents.guest_ids(uow.session, document_id):
                raise invalid_field(field, "ALREADY_INVITED")
            await documents.invite(
                uow.session,
                organization_id,
                document_id,
                user_id=guest_id,
                invited_by=actor_id,
                invited_at=clock.now(),
            )
            await journal(
                uow, policy, AuditOperation.GUEST_INVITED, "document", document_id,
                {"user_id": str(guest_id)},
            )  # fmt: skip
            views = await self._views(uow, policy, document_id)
            view = next(v for v in views if v.record.user_id == guest_id)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def revoke(self, policy: AccessPolicy, document_id: UUID, user_id: UUID) -> None:
        """Also on a sealed document: removing an access is always possible."""
        organization_id, _ = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            await self._managed(uow, policy, document_id)
            if not await documents.revoke_guest(
                uow.session, organization_id, document_id, user_id, clock.now()
            ):
                raise NotFoundError()
            await journal(
                uow, policy, AuditOperation.GUEST_REVOKED, "document", document_id,
                {"user_id": str(user_id)},
            )  # fmt: skip

    async def _managed(
        self, uow: UnitOfWork, policy: AccessPolicy, document_id: UUID, *, lock: bool = True
    ) -> DocumentRecord:
        """Read with the rights (`404`), then `document.invite` (`403`)."""
        record = await read_document(uow, policy, document_id, lock=lock)
        policy.require(Permission.DOCUMENT_INVITE, await load_target(uow, record))
        return record

    async def _views(
        self, uow: UnitOfWork, policy: AccessPolicy, document_id: UUID
    ) -> builtins.list[GuestView]:
        organization_id, _ = member(policy)
        records = await documents.guests(uow.session, organization_id, document_id)
        names = await display_names(uow, organization_id, [r.user_id for r in records])
        return [GuestView(r, names.get(r.user_id, "")) for r in records]
