"""Ask for the export of a document, follow it, download it (E13.4b, ADR 0093; INV-4, INV-5, INV-6).

An export belongs to its requester: anybody else gets the `404` of an export that does not exist.
The download link is a token of 60 s (`ActionTokens`), redeemed without a session: the rights are
read from the database again at that moment (member, `document.read`, `document.export`), as is the
state of the export. The second factor is the one of the request that gave the link, signed in it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.events import Outbox
from kimoko.core.idempotency import CommitHook
from kimoko.core.ids import new_id
from kimoko.core.security.access import AccessPolicy, PolicyRegistry
from kimoko.core.security.action_tokens import (
    ActionPurpose,
    ActionTokens,
    InvalidActionTokenError,
)
from kimoko.core.security.permissions import Permission
from kimoko.core.tenancy import TenantContext
from kimoko.modules.archiving.events import ExportRequested
from kimoko.modules.archiving.repositories import exports
from kimoko.modules.archiving.repositories.exports import ExportRow
from kimoko.modules.documents.api import (
    PublishableDocument,
    read_publishable_document,
    read_scope_catalog,
)
from kimoko.modules.identity.api import SECOND_FACTOR, member_policy
from kimoko.modules.storage.api import (
    FileRole,
    FileService,
    ObjectStore,
    OrganizationKeys,
    decrypt_stream,
    object_context,
)

__all__ = [
    "ExportDownload",
    "ExportLink",
    "ExportService",
    "ExportView",
    "exportable_document",
    "requester_policy",
]

LINK_TTL: Final = timedelta(seconds=60)


@dataclass(frozen=True, slots=True)
class ExportLink:
    token: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class ExportView:
    row: ExportRow
    link: ExportLink | None = None  # only for a ready export, not expired


@dataclass(frozen=True, slots=True)
class ExportDownload:
    filename: str
    size_bytes: int
    chunks: AsyncIterator[bytes]


async def requester_policy(
    uow: UnitOfWork,
    organization_id: UUID,
    user_id: UUID,
    registry: PolicyRegistry,
    *,
    second_factor: bool,
) -> AccessPolicy | None:
    """The rights of the requester as they are now; `None` once the membership ended.
    `second_factor`: what the authenticated request attested (event or signed link)."""
    policy = await member_policy(uow, organization_id, user_id, registry)
    if policy is None:
        return None
    return AccessPolicy(replace(policy.context, mfa=second_factor), registry, SECOND_FACTOR)


async def exportable_document(
    uow: UnitOfWork, policy: AccessPolicy, document_id: UUID, *, lock: bool = False
) -> PublishableDocument:
    """`404` unless the caller reads the document, then `document.export` (`403`)."""
    document = await read_publishable_document(uow, policy, document_id, lock=lock)
    policy.require(Permission.DOCUMENT_EXPORT, document.target)
    return document


def _downloadable(row: ExportRow) -> bool:
    return row.state == "ready" and row.expires_at is not None and row.expires_at > clock.now()


def _member(context: TenantContext) -> tuple[UUID, UUID]:
    if context.organization_id is None or context.user_id is None:
        raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
    return context.organization_id, context.user_id


class ExportService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        registry: PolicyRegistry,
        tokens: ActionTokens,
        store: ObjectStore,
        keys: OrganizationKeys,
    ) -> None:
        self._sessions, self._registry, self._tokens = sessions, registry, tokens
        self._store, self._keys = store, keys
        self._audit = AuditLog()

    async def request(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        on_commit: CommitHook[ExportView] | None = None,
    ) -> ExportView:
        """`409 NO_ARCHIVED_PAGE` without anything to export (C1), `409 EXPORT_IN_PROGRESS` by the
        unique index: one export under way per document and requester (C9)."""
        organization_id, user_id = _member(policy.context)
        actor = AuditActor.of(policy.context)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            document = await exportable_document(uow, policy, document_id)
            catalog = await read_scope_catalog(uow, organization_id, document.id)
            if not any(page.state == "archived" for page in catalog.pages):
                raise KimokoError(ErrorCode.NO_ARCHIVED_PAGE)
            view = ExportView(ExportRow(new_id(), document.id, user_id, clock.now(), "requested"))
            await exports.insert(uow.session, organization_id, view.row)
            await Outbox().add(
                uow,
                actor,
                ExportRequested(
                    export_id=view.row.id,
                    document_id=document.id,
                    second_factor=policy.context.mfa,
                ),
            )
            await self._audit.append(
                uow,
                actor,
                AuditOperation.EXPORT_CREATED,
                "document_export",
                view.row.id,
                {"document_id": str(document.id)},
            )
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def read(self, policy: AccessPolicy, export_id: UUID) -> ExportView:
        organization_id, user_id = _member(policy.context)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            row = await self._own(uow, organization_id, user_id, export_id)
            await exportable_document(uow, policy, row.document_id)
        if not _downloadable(row):
            # Past its time, before the daily task says so: never shown as ready.
            return ExportView(replace(row, state="expired") if row.state == "ready" else row)
        token, expires_at = self._tokens.issue(
            ActionPurpose.EXPORT_DOWNLOAD,
            organization_id=organization_id,
            user_id=user_id,
            data={"export": str(export_id), "mfa": str(policy.context.mfa)},
            ttl=LINK_TTL,
        )
        return ExportView(row, ExportLink(token, expires_at))

    async def open(self, token: str) -> ExportDownload:
        """Redeem a link: every refusal is the same `404`."""
        try:
            organization_id, user_id = self._tokens.subject(token)
            claims = self._tokens.verify(
                token,
                ActionPurpose.EXPORT_DOWNLOAD,
                organization_id=organization_id,
                user_id=user_id,
            )
            export_id = UUID(claims.data["export"])
        except (InvalidActionTokenError, KeyError, ValueError):
            raise NotFoundError() from None
        scope = TenantContext.for_member(organization_id, user_id, (), mfa=False).db_scope()
        async with UnitOfWork(self._sessions, scope) as uow:
            row = await self._own(uow, organization_id, user_id, export_id)
            policy = await requester_policy(
                uow,
                organization_id,
                user_id,
                self._registry,
                second_factor=claims.data.get("mfa") == "True",
            )
            if policy is None or not _downloadable(row):
                raise NotFoundError()
            try:
                document = await exportable_document(uow, policy, row.document_id)
            except KimokoError:  # the right was withdrawn since the link
                raise NotFoundError() from None
            assert row.file_id is not None  # ck_document_export_ready
            assert row.size_bytes is not None
            file = await FileService(self._store).get(uow, organization_id, row.file_id)
            dek = await self._keys.dek(uow, organization_id, create=False)
            await self._audit.append(
                uow,
                AuditActor.of(policy.context),
                AuditOperation.FILE_ACCESSED,
                "file_object",
                file.id,
                {"role": FileRole.EXPORT_PACKAGE.value},
            )
        return ExportDownload(
            f"{document.slug}-export.zip",
            row.size_bytes,
            decrypt_stream(
                dek,
                self._store.get_stream(file.bucket, file.object_key),
                context=object_context(file.bucket, file.object_key),
            ),
        )

    async def _own(
        self, uow: UnitOfWork, organization_id: UUID, user_id: UUID, export_id: UUID
    ) -> ExportRow:
        row = await exports.read(uow.session, organization_id, export_id)
        if row is None or row.requested_by != user_id:  # RLS says the same
            raise NotFoundError()
        return row
