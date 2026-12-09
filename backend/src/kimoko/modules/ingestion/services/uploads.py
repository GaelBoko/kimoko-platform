"""Multipart upload straight from the browser (E3.3b; API-09, SEC-07/08).

`announce` refuses early (type, size), starts the multipart upload in the `working` bucket under a
transit key and returns presigned part URLs. `refresh` re-signs the parts the store does not hold
yet (a weak connection loses URLs before the file). `complete` trusts the **store's** list of parts,
not the browser's: all parts present and the total size equal to the announce, else
`UPLOAD_INCOMPLETE`; then it assembles the object and emits `UploadCompleted`, which starts the
verification of size, hash and real type (E3.3c). The plain text sits in the transit key only until
that verification re-writes it encrypted (ADR 0021).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, ids
from kimoko.core.audit import AuditActor
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.events import Outbox
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.api import (
    ConsentUploadTarget,
    DraftUploadTarget,
    has_invitation,
)
from kimoko.modules.ingestion.domain.uploads import (
    UploadPurpose,
    part_size_for,
    validate_announcement,
)
from kimoko.modules.ingestion.events import UploadCompleted
from kimoko.modules.ingestion.policies import UPLOAD_PERMISSIONS, UploadTarget
from kimoko.modules.ingestion.repositories import uploads
from kimoko.modules.ingestion.repositories.uploads import UploadRecord
from kimoko.modules.storage.api import Bucket, ObjectStore, UploadedPart, is_sha256

__all__ = ["PartUrl", "UploadPlan", "UploadService"]

URL_TTL = timedelta(minutes=15)  # a part URL; `parts:refresh` signs again
UPLOAD_TTL = timedelta(hours=24)  # H-24: an interrupted upload can resume for a day


@dataclass(frozen=True, slots=True)
class PartUrl:
    part_number: int
    url: str


@dataclass(frozen=True, slots=True)
class UploadPlan:
    upload: UploadRecord
    parts: list[PartUrl]
    urls_expire_at: datetime


class UploadService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        store: ObjectStore,
        outbox: Outbox | None = None,
    ) -> None:
        self._sessions = sessions
        self._store = store
        self._outbox = outbox or Outbox()

    async def announce(
        self,
        policy: AccessPolicy,
        *,
        purpose: UploadPurpose,
        filename: str,
        media_type: str,
        size_bytes: int,
        sha256: str,
        on_commit: CommitHook[UploadPlan] | None = None,
    ) -> UploadPlan:
        context = policy.context
        organization_id, user_id = _member(policy)
        await self._require_upload(policy, purpose, organization_id, user_id)
        validate_announcement(purpose, media_type, size_bytes)
        if not is_sha256(sha256) or not filename.strip():
            raise KimokoError(ErrorCode.VALIDATION_ERROR)
        upload_id = ids.new_id()
        key = f"{organization_id}/uploads/{upload_id}"
        part_size = part_size_for(size_bytes)
        now = clock.now()
        s3_upload_id = await self._store.create_multipart(Bucket.WORKING, key)
        try:
            async with UnitOfWork(self._sessions, context.db_scope()) as uow:
                await uploads.insert(
                    uow.session,
                    upload_id=upload_id,
                    organization_id=organization_id,
                    purpose=purpose,
                    filename=filename.strip()[:255],
                    media_type=media_type,
                    size_bytes=size_bytes,
                    sha256=sha256,
                    s3_upload_id=s3_upload_id,
                    working_key=key,
                    part_size=part_size,
                    expires_at=now + UPLOAD_TTL,
                    created_by=user_id,
                )
                record = await uploads.get(uow.session, organization_id, user_id, upload_id)
                assert record is not None
                plan = await self._plan(record, range(1, record.part_count + 1), now)
                if on_commit is not None:
                    await on_commit(uow, plan)
        except BaseException:
            await self._store.abort_multipart(Bucket.WORKING, key, s3_upload_id)
            raise
        return plan

    async def _require_upload(
        self, policy: AccessPolicy, purpose: UploadPurpose, organization_id: UUID, user_id: UUID
    ) -> None:
        target: object = UploadTarget(organization_id)
        if purpose is UploadPurpose.BLOCK_FILE:
            async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
                invited = await has_invitation(uow.session, organization_id, user_id)
            target = DraftUploadTarget(organization_id, invited)
        elif purpose is UploadPurpose.CONSENT_PROOF:
            target = ConsentUploadTarget(organization_id)
        policy.require(UPLOAD_PERMISSIONS[purpose], target)

    async def refresh(self, policy: AccessPolicy, upload_id: UUID) -> UploadPlan:
        organization_id, user_id = _member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record = await self._own(uow, organization_id, user_id, upload_id)
        now = clock.now()
        if record.completed_at is not None or record.expires_at <= now:
            raise KimokoError(ErrorCode.UPLOAD_EXPIRED)
        held = {p.part_number for p in await self._held(record)}
        missing = [n for n in range(1, record.part_count + 1) if n not in held]
        return await self._plan(record, missing, now)

    async def complete(
        self,
        policy: AccessPolicy,
        upload_id: UUID,
        *,
        on_commit: CommitHook[UploadRecord] | None = None,
    ) -> UploadRecord:
        organization_id, user_id = _member(policy)
        context = policy.context
        async with UnitOfWork(self._sessions, context.db_scope()) as uow:
            record = await uploads.get(uow.session, organization_id, user_id, upload_id, lock=True)
            if record is None:
                raise NotFoundError()
            if record.completed_at is None:
                if record.expires_at <= clock.now():
                    raise KimokoError(ErrorCode.UPLOAD_EXPIRED)
                parts = await self._held(record)
                _require_all(record, parts)
                await self._store.complete_multipart(
                    Bucket.WORKING, record.working_key, record.s3_upload_id, parts
                )
                await uploads.mark_completed(uow.session, organization_id, upload_id, clock.now())
                await self._outbox.add(
                    uow, AuditActor.of(context), UploadCompleted(upload_id=upload_id)
                )
                record = await self._own(uow, organization_id, user_id, upload_id)
            if on_commit is not None:
                await on_commit(uow, record)
        return record

    async def get(self, policy: AccessPolicy, upload_id: UUID) -> UploadRecord:
        organization_id, user_id = _member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            return await self._own(uow, organization_id, user_id, upload_id)

    # --- Internals -------------------------------------------------------------------------

    async def _own(
        self, uow: UnitOfWork, organization_id: UUID, user_id: UUID, upload_id: UUID
    ) -> UploadRecord:
        record = await uploads.get(uow.session, organization_id, user_id, upload_id)
        if record is None:
            raise NotFoundError()  # absent, someone else's or another organisation's (INV-5)
        return record

    async def _held(self, record: UploadRecord) -> list[UploadedPart]:
        return sorted(
            await self._store.list_parts(Bucket.WORKING, record.working_key, record.s3_upload_id),
            key=lambda p: p.part_number,
        )

    async def _plan(
        self, record: UploadRecord, numbers: range | list[int], now: datetime
    ) -> UploadPlan:
        urls = [
            PartUrl(
                n,
                await self._store.presign_part(
                    Bucket.WORKING, record.working_key, record.s3_upload_id, n, expires=URL_TTL
                ),
            )
            for n in numbers
        ]
        return UploadPlan(record, urls, now + URL_TTL)


def _member(policy: AccessPolicy) -> tuple[UUID, UUID]:
    context = policy.context
    if context.organization_id is None or context.user_id is None:
        raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
    return context.organization_id, context.user_id


def _require_all(record: UploadRecord, parts: list[UploadedPart]) -> None:
    """Every part 1..N held by the store, each of the announced size but the last."""
    numbers = [p.part_number for p in parts]
    sizes_ok = all(
        p.size_bytes == record.part_size for p in parts if p.part_number < record.part_count
    )
    if (
        numbers != list(range(1, record.part_count + 1))
        or not sizes_ok
        or sum(p.size_bytes for p in parts) != record.announced_size
    ):
        raise KimokoError(ErrorCode.UPLOAD_INCOMPLETE)
