"""Life of a publication online (DOMAIN_MODEL.md §9.15, R17, H-23; E12.1a, ADR 0083; E12.1b,
ADR 0084).

- `withdraw`: a person withdraws a `published` or `suspended` publication. The document is read
  with the rights of the caller and locked, then `publication.withdraw` is required (author of the
  document, archivist, administrator; anyone else: `404`). Reason: 10 to 1000 characters.
- `expire_due`: the daily task (`publication.expire_due`) moves to `expired` every
  `published` publication whose `expires_at` has passed, one transaction each. `public-api`
  already hides it from that instant (API-17); the task deletes its public copy.
- `suspend` (moderation, H-12) and `resume` (DOM-11): the administrator of the organisation
  (`publication.suspend`; anyone else: `404`) moves a `published` publication to `suspended`
  (reason: 10 to 1000 characters) and back. The publisher deletes the public copy on suspension
  and makes the recorded copy again on resumption; `ended_at` stays null.
- `suspend_by_platform`, `resume_by_platform`, `find_by_platform` (E13.5c, API-11, ADR 0095):
  `platform_operator`, in the platform context, finds a publication in force through the
  `SECURITY DEFINER` functions (identifier, organisation, state), then moves it in a transaction
  of that organisation which locks and writes the request and the publication only (the
  document is never read). Same history, journal and event as the administrator, in the chain of
  the organisation, with `via: "platform"` and the role `platform_operator`.
- `withdraw_emptied` (E12.3, ADR 0087): the system withdraws a `published` or `suspended`
  publication left without any page (the last one removed after a revoked consent), in the
  caller's transaction; the history and the journal carry a cause code, never a person.

All, in one transaction: the request then the publication locked (the order of the publisher,
ADR 0080), the state of both moved (`ended_at` for an end), the history entry (`WITHDRAWN` or
`SUSPENDED` with the reason and the member, `RESUMED` with the member, `EXPIRED` by the system),
the journal (identifiers, states and the length of the reason, never its text) and the event in
the outbox. The publisher alone writes the public zone (INV-3); the archived pages are never touched
(INV-1).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import NotFoundError
from kimoko.core.events import Outbox
from kimoko.core.hashing import JsonValue
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.api import read_publishable_document
from kimoko.modules.publication.domain.moderation import PlatformPublicationTarget
from kimoko.modules.publication.domain.override import require_reason
from kimoko.modules.publication.domain.publication_state import (
    ENDED_STATES,
    PublicationState,
    can_move,
    require_move,
)
from kimoko.modules.publication.domain.request_state import RequestState, require_transition
from kimoko.modules.publication.events import (
    PublicationExpired,
    PublicationResumed,
    PublicationSuspended,
    PublicationWithdrawn,
)
from kimoko.modules.publication.repositories import moderation, publications, requests
from kimoko.modules.publication.repositories.publications import PublicationRecord
from kimoko.modules.publication.repositories.requests import RequestRecord

__all__ = [
    "EXPIRY_ACTOR",
    "PublicationLifecycleService",
    "PublicationMove",
    "moderate",
    "move_by_member",
    "withdraw_emptied",
]

EXPIRY_ACTOR: Final = AuditActor.system_actor("system:publication-expiry")
PLATFORM_OPERATOR: Final = "platform_operator"
_log = structlog.get_logger(__name__)

_HISTORY: Final = {
    PublicationState.WITHDRAWN: publications.WITHDRAWN,
    PublicationState.EXPIRED: publications.EXPIRED,
    PublicationState.SUSPENDED: publications.SUSPENDED,
    PublicationState.PUBLISHED: publications.RESUMED,
}
_EVENT: Final = {
    PublicationState.WITHDRAWN: PublicationWithdrawn,
    PublicationState.EXPIRED: PublicationExpired,
    PublicationState.SUSPENDED: PublicationSuspended,
    PublicationState.PUBLISHED: PublicationResumed,
}
_OPERATION: Final = {
    PublicationState.WITHDRAWN: AuditOperation.PUBLICATION_WITHDRAWN,
    PublicationState.EXPIRED: AuditOperation.PUBLICATION_EXPIRED,
    PublicationState.SUSPENDED: AuditOperation.PUBLICATION_SUSPENDED,
    PublicationState.PUBLISHED: AuditOperation.PUBLICATION_RESUMED,
}


@dataclass(frozen=True, slots=True)
class PublicationMove:
    publication_id: UUID
    request_id: UUID
    state: PublicationState
    ended_at: datetime | None  # set for `withdrawn` and `expired` only


class PublicationLifecycleService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def withdraw(
        self,
        policy: AccessPolicy,
        publication_id: UUID,
        reason: str,
        *,
        on_commit: CommitHook[PublicationMove] | None = None,
    ) -> PublicationMove:
        text = require_reason(reason)
        return await self._by_member(
            policy,
            publication_id,
            Permission.PUBLICATION_WITHDRAW,
            PublicationState.WITHDRAWN,
            history={"reason": text},
            journal={"reason_length": len(text)},
            on_commit=on_commit,
        )

    async def suspend(
        self,
        policy: AccessPolicy,
        publication_id: UUID,
        reason: str,
        *,
        on_commit: CommitHook[PublicationMove] | None = None,
    ) -> PublicationMove:
        text = require_reason(reason)
        return await self._by_member(
            policy,
            publication_id,
            Permission.PUBLICATION_SUSPEND,
            PublicationState.SUSPENDED,
            history={"reason": text},
            journal={"reason_length": len(text)},
            on_commit=on_commit,
        )

    async def resume(
        self,
        policy: AccessPolicy,
        publication_id: UUID,
        *,
        on_commit: CommitHook[PublicationMove] | None = None,
    ) -> PublicationMove:
        return await self._by_member(
            policy,
            publication_id,
            Permission.PUBLICATION_SUSPEND,
            PublicationState.PUBLISHED,
            history={},
            journal={},
            on_commit=on_commit,
        )

    async def _by_member(
        self,
        policy: AccessPolicy,
        publication_id: UUID,
        permission: Permission,
        target: PublicationState,
        *,
        history: Mapping[str, JsonValue],
        journal: Mapping[str, str | int],
        on_commit: CommitHook[PublicationMove] | None,
    ) -> PublicationMove:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            moved = await move_by_member(
                uow, policy, publication_id, permission, target, history=history, journal=journal
            )
            if on_commit is not None:
                await on_commit(uow, moved)
        return moved

    async def find_by_platform(
        self, policy: AccessPolicy, org_slug: str, slug: str
    ) -> PlatformPublicationTarget:
        """The publication in force `slug` of organisation `org_slug` (`404` otherwise)."""
        policy.require(Permission.PUBLICATION_SUSPEND)  # 403, or MFA_REQUIRED (SEC-01)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            target = await moderation.find(uow.session, org_slug, slug)
        if target is None:
            raise NotFoundError()
        policy.require(Permission.PUBLICATION_SUSPEND, target)
        return target

    async def suspend_by_platform(
        self,
        policy: AccessPolicy,
        publication_id: UUID,
        reason: str,
        *,
        on_commit: CommitHook[PublicationMove] | None = None,
    ) -> PublicationMove:
        text = require_reason(reason)
        return await self.move_by_platform(
            policy,
            publication_id,
            PublicationState.SUSPENDED,
            history={"reason": text},
            journal={"reason_length": len(text)},
            on_commit=on_commit,
        )

    async def resume_by_platform(
        self,
        policy: AccessPolicy,
        publication_id: UUID,
        *,
        on_commit: CommitHook[PublicationMove] | None = None,
    ) -> PublicationMove:
        return await self.move_by_platform(
            policy,
            publication_id,
            PublicationState.PUBLISHED,
            history={},
            journal={},
            on_commit=on_commit,
        )

    async def move_by_platform(
        self,
        policy: AccessPolicy,
        publication_id: UUID,
        target: PublicationState,
        *,
        history: Mapping[str, JsonValue],
        journal: Mapping[str, str | int],
        on_commit: CommitHook[PublicationMove] | None,
    ) -> PublicationMove:
        """Platform context only: located in the platform scope, then moved in the scope of its
        organisation, which sees the request and the publication only; never `documents.api`."""
        policy.require(Permission.PUBLICATION_SUSPEND)  # 403, or MFA_REQUIRED (SEC-01)
        operator = policy.context.user_id
        if operator is None:
            raise NotFoundError()
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            located = await moderation.locate(uow.session, publication_id)
        if located is None:
            raise NotFoundError()  # unknown, or neither published nor suspended
        policy.require(Permission.PUBLICATION_SUSPEND, located)
        org = located.organization_id
        async with UnitOfWork(self._sessions, DbScope.for_organization(org, operator)) as uow:
            found = await publications.read_publication(uow.session, org, publication_id)
            if found is None:
                raise NotFoundError()
            request, publication = await _locked(uow, org, found)
            moved = await _move(
                uow,
                AuditActor.user(operator, [PLATFORM_OPERATOR]),
                request,
                publication,
                target,
                actor_id=operator,
                history=history,
                journal={**journal, "via": "platform"},
            )
            if on_commit is not None:
                await on_commit(uow, moved)
        return moved

    async def expire_due(self, organization_ids: Iterable[UUID]) -> int:
        """The number of publications expired. An organisation's failure stops the run (the job
        fails and is visible; the next run takes what is left)."""
        expired = 0
        for organization_id in organization_ids:
            scope = DbScope.for_organization(organization_id)
            async with UnitOfWork(self._sessions, scope) as uow:
                due = await publications.due_for_expiry(uow.session, organization_id, clock.now())
            for publication_id in due:
                async with UnitOfWork(self._sessions, scope) as uow:
                    if await self._expire_one(uow, organization_id, publication_id):
                        expired += 1
        _log.info("publications_expired", count=expired)
        return expired

    @staticmethod
    async def _expire_one(uow: UnitOfWork, organization_id: UUID, publication_id: UUID) -> bool:
        found = await publications.read_publication(uow.session, organization_id, publication_id)
        if found is None:
            return False
        request, publication = await _locked(uow, organization_id, found)
        now = clock.now()
        if (
            not can_move(publication.state, PublicationState.EXPIRED)
            or publication.expires_at is None
            or publication.expires_at > now
        ):
            return False  # withdrawn, suspended or prolonged meanwhile
        expires_at = publication.expires_at.isoformat()
        await _move(
            uow,
            EXPIRY_ACTOR,
            request,
            publication,
            PublicationState.EXPIRED,
            actor_id=None,
            history={"expires_at": expires_at},
            journal={"expires_at": expires_at},
        )
        return True


async def move_by_member(
    uow: UnitOfWork,
    policy: AccessPolicy,
    publication_id: UUID,
    permission: Permission,
    target: PublicationState,
    *,
    history: Mapping[str, JsonValue],
    journal: Mapping[str, str | int],
) -> PublicationMove:
    """In the caller's transaction: the document read with the caller's rights and locked, then
    `permission` required on it (`404` otherwise: the publication is reached through its
    document), then the move. Also used by the handling of a report (E12.2b), in its own
    transaction, so the report and the move are written together."""
    organization_id = policy.context.organization_id
    user_id = policy.context.user_id
    if organization_id is None or user_id is None:
        raise NotFoundError()  # an organisation context and a member only
    found = await publications.read_publication(uow.session, organization_id, publication_id)
    if found is None:
        raise NotFoundError()
    document = await read_publishable_document(uow, policy, found.document_id, lock=True)
    policy.require(permission, document.target)
    request, publication = await _locked(uow, organization_id, found)
    return await _move(
        uow,
        AuditActor.of(policy.context),
        request,
        publication,
        target,
        actor_id=user_id,
        history=history,
        journal=journal,
    )


async def moderate(
    uow: UnitOfWork,
    policy: AccessPolicy,
    publication_id: UUID,
    target: PublicationState,
    reason: str,
) -> PublicationMove:
    """Suspend or withdraw with a reason, in the caller's transaction (E12.2b): the same rights,
    history and journal as `suspend` and `withdraw`."""
    permission = {
        PublicationState.SUSPENDED: Permission.PUBLICATION_SUSPEND,
        PublicationState.WITHDRAWN: Permission.PUBLICATION_WITHDRAW,
    }[target]
    text = require_reason(reason)
    return await move_by_member(
        uow,
        policy,
        publication_id,
        permission,
        target,
        history={"reason": text},
        journal={"reason_length": len(text)},
    )


async def withdraw_emptied(
    uow: UnitOfWork, actor: AuditActor, organization_id: UUID, publication_id: UUID, *, cause: str
) -> PublicationMove | None:
    """The system withdraws a publication that no longer holds any page, in the caller's
    transaction (its locks taken again: same order). None when it cannot be withdrawn (already
    ended or unknown). `cause` is a code (`consent_revoked`), never a text nor a person."""
    found = await publications.read_publication(uow.session, organization_id, publication_id)
    if found is None:
        return None
    request, publication = await _locked(uow, organization_id, found)
    if not can_move(publication.state, PublicationState.WITHDRAWN):
        return None
    return await _move(
        uow,
        actor,
        request,
        publication,
        PublicationState.WITHDRAWN,
        actor_id=None,
        history={"cause": cause},
        journal={"cause": cause},
    )


async def _locked(
    uow: UnitOfWork, organization_id: UUID, found: PublicationRecord
) -> tuple[RequestRecord, PublicationRecord]:
    """The request, then the publication, locked (`FOR UPDATE`)."""
    request = await requests.read(uow.session, organization_id, found.request_id, lock=True)
    publication = await publications.read_publication(
        uow.session, organization_id, found.id, lock=True
    )
    if request is None or publication is None:
        raise NotFoundError()
    return request, publication


async def _move(
    uow: UnitOfWork,
    actor: AuditActor,
    request: RequestRecord,
    publication: PublicationRecord,
    target: PublicationState,
    *,
    actor_id: UUID | None,
    history: Mapping[str, JsonValue],
    journal: Mapping[str, str | int],
) -> PublicationMove:
    require_move(publication.state, target)
    require_transition(request.state, RequestState(target.value))
    org = request.organization_id
    now = clock.now()
    ended_at = now if target in ENDED_STATES else None
    await publications.move_publication(uow.session, org, publication.id, target, ended_at=ended_at)
    await requests.set_state(uow.session, org, request.id, RequestState(target.value), at=now)
    await publications.insert_history(
        uow.session,
        organization_id=org,
        request_id=request.id,
        publication_id=publication.id,
        event=_HISTORY[target],
        at=now,
        details=history,
        actor_id=actor_id,
    )
    await Outbox().add(
        uow,
        actor,
        _EVENT[target](
            publication_id=publication.id,
            request_id=request.id,
            document_id=publication.document_id,
        ),
    )
    await AuditLog().append(
        uow,
        actor,
        _OPERATION[target],
        "publication",
        publication.id,
        {
            "request_id": str(request.id),
            "document_id": str(publication.document_id),
            "from_state": publication.state.value,
            "to_state": target.value,
            **journal,
        },
    )
    return PublicationMove(publication.id, request.id, target, ended_at)
