"""End of life of a publication (DOMAIN_MODEL.md §9.15, R17, H-23; E12.1a, ADR 0083).

- `withdraw`: a person withdraws a `published` or `suspended` publication. The document is read
  with the rights of the caller and locked, then `publication.withdraw` is required (author of the
  document, archivist, administrator; anyone else: `404`). Reason: 10 to 1000 characters.
- `expire_due`: the daily task (`publication.expire_due`) moves to `expired` every
  `published` publication whose `expires_at` has passed, one transaction each. `public-api`
  already hides it from that instant (API-17); the task deletes its public copy.

Both, in one transaction: the request then the publication locked (the order of the publisher,
ADR 0080), the state of both moved with `ended_at`, the history entry (`WITHDRAWN` with the reason
and the member, or `EXPIRED` by the system), the journal (identifiers, states and the length of
the reason, never its text) and `PublicationWithdrawn` or `PublicationExpired` in the outbox.
The publisher alone deletes the public copy (INV-3); the archived pages are never touched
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
from kimoko.modules.publication.domain.override import require_reason
from kimoko.modules.publication.domain.publication_state import (
    PublicationState,
    can_move,
    require_move,
)
from kimoko.modules.publication.domain.request_state import RequestState, require_transition
from kimoko.modules.publication.events import PublicationExpired, PublicationWithdrawn
from kimoko.modules.publication.repositories import publications, requests
from kimoko.modules.publication.repositories.publications import PublicationRecord
from kimoko.modules.publication.repositories.requests import RequestRecord

__all__ = ["EXPIRY_ACTOR", "PublicationEnd", "PublicationLifecycleService"]

EXPIRY_ACTOR: Final = AuditActor.system_actor("system:publication-expiry")
_log = structlog.get_logger(__name__)

_HISTORY: Final = {
    PublicationState.WITHDRAWN: publications.WITHDRAWN,
    PublicationState.EXPIRED: publications.EXPIRED,
}
_EVENT: Final = {
    PublicationState.WITHDRAWN: PublicationWithdrawn,
    PublicationState.EXPIRED: PublicationExpired,
}
_OPERATION: Final = {
    PublicationState.WITHDRAWN: AuditOperation.PUBLICATION_WITHDRAWN,
    PublicationState.EXPIRED: AuditOperation.PUBLICATION_EXPIRED,
}


@dataclass(frozen=True, slots=True)
class PublicationEnd:
    publication_id: UUID
    request_id: UUID
    state: PublicationState
    ended_at: datetime


class PublicationLifecycleService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def withdraw(
        self,
        policy: AccessPolicy,
        publication_id: UUID,
        reason: str,
        *,
        on_commit: CommitHook[PublicationEnd] | None = None,
    ) -> PublicationEnd:
        text = require_reason(reason)
        organization_id = policy.context.organization_id
        user_id = policy.context.user_id
        if organization_id is None or user_id is None:
            raise NotFoundError()  # an organisation context and a member only
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            found = await publications.read_publication(
                uow.session, organization_id, publication_id
            )
            if found is None:
                raise NotFoundError()
            document = await read_publishable_document(uow, policy, found.document_id, lock=True)
            policy.require(Permission.PUBLICATION_WITHDRAW, document.target)
            request, publication = await _locked(uow, organization_id, found)
            ended = await _end(
                uow,
                AuditActor.of(policy.context),
                request,
                publication,
                PublicationState.WITHDRAWN,
                actor_id=user_id,
                history={"reason": text},
                journal={"reason_length": len(text)},
            )
            if on_commit is not None:
                await on_commit(uow, ended)
        return ended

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
        await _end(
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


async def _end(
    uow: UnitOfWork,
    actor: AuditActor,
    request: RequestRecord,
    publication: PublicationRecord,
    target: PublicationState,
    *,
    actor_id: UUID | None,
    history: Mapping[str, JsonValue],
    journal: Mapping[str, str | int],
) -> PublicationEnd:
    require_move(publication.state, target)
    require_transition(request.state, RequestState(target.value))
    org = request.organization_id
    now = clock.now()
    await publications.end_publication(uow.session, org, publication.id, target, at=now)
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
    return PublicationEnd(publication.id, request.id, target, now)
