"""The options of a publication in force (`PATCH /publications/{id}`; E12.1c2, ADR 0085).

The end date (`expires_at`), the download terms and the future pages (H-03) change while the
publication is `published` or `suspended`; ended (`withdrawn`, `expired`), it is never changed
(`409`). The document is read with the caller's rights and locked, then `publication.authorize`
is required on it (the author of the document, the archivist of an institutional fund, the
administrator; anyone else: `404`). Then the request and the publication are locked (the order of
the publisher, ADR 0080) and `If-Match` is checked against the version of the detail (`428`,
`412`).

The request and the publication change together: a copy made again (`publisher rebuild`,
resumption) compares the options of the request with those the publication recorded (ADR 0073).
A new `expires_at` is in the future (`422`; to end now is to withdraw); `null` removes the end.
In the same transaction: the history entry `UPDATED` (the fields, their old and new values: a
date, a term, a flag, never content), the journal `PUBLICATION_UPDATED` and `PublicationUpdated`
in the outbox; the publisher updates the public row (INV-3). Nothing changes: no trace at all.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from typing import Any, Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError, NotFoundError
from kimoko.core.etag import check_if_match, etag_of
from kimoko.core.events import Outbox
from kimoko.core.hashing import JsonValue
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.api import read_publishable_document
from kimoko.modules.publication.domain.options import RequestOptions, validate_options
from kimoko.modules.publication.domain.publication_state import require_live
from kimoko.modules.publication.events import PublicationUpdated
from kimoko.modules.publication.repositories import publications, requests

__all__ = ["OPTION_FIELDS", "PublicationOptionsService"]

OPTION_FIELDS: Final = ("expires_at", "download_terms", "include_future_pages")


def _json(value: datetime | str | bool | None) -> JsonValue:
    return value.isoformat() if isinstance(value, datetime) else value


def _checked(current: RequestOptions, changes: Mapping[str, Any], now: datetime) -> RequestOptions:
    """The options with the changes, checked; an end date already passed and not sent is kept
    as it is (the daily task ends the publication)."""
    if not changes:
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR, field_errors=[FieldError("body", "EMPTY", "empty")]
        )
    merged = replace(current, **changes)
    sent_date = merged.expires_at if "expires_at" in changes else None
    validate_options(replace(merged, expires_at=sent_date), now=now)
    return merged


class PublicationOptionsService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def update(
        self,
        policy: AccessPolicy,
        publication_id: UUID,
        *,
        if_match: str | None,
        changes: Mapping[str, Any],
    ) -> bool:
        """True when an option changed. `changes` holds the fields sent (`OPTION_FIELDS`)."""
        organization_id = policy.context.organization_id
        user_id = policy.context.user_id
        if organization_id is None or user_id is None:
            raise NotFoundError()  # an organisation context and a member only
        org = organization_id
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            found = await publications.read_publication(uow.session, org, publication_id)
            if found is None:
                raise NotFoundError()
            document = await read_publishable_document(uow, policy, found.document_id, lock=True)
            policy.require(Permission.PUBLICATION_AUTHORIZE, document.target)
            request = await requests.read(uow.session, org, found.request_id, lock=True)
            publication = await publications.read_publication(
                uow.session, org, publication_id, lock=True
            )
            if request is None or publication is None:
                raise NotFoundError()
            check_if_match(if_match, etag_of(publication.id, request.updated_at))
            require_live(publication.state)
            now = clock.now()
            merged = _checked(request.options, changes, now)
            changed: dict[str, JsonValue] = {
                name: {"from": _json(getattr(request.options, name)), "to": _json(value)}
                for name in OPTION_FIELDS
                if (value := getattr(merged, name)) != getattr(request.options, name)
            }
            if not changed:
                return False
            await requests.update_options(uow.session, org, request.id, merged, at=now)
            await publications.set_options(
                uow.session,
                org,
                publication.id,
                expires_at=merged.expires_at,
                download_terms=merged.download_terms,
            )
            await publications.insert_history(
                uow.session,
                organization_id=org,
                request_id=request.id,
                publication_id=publication.id,
                event=publications.UPDATED,
                at=now,
                details=changed,
                actor_id=user_id,
            )
            actor = AuditActor.of(policy.context)
            future_on = merged.include_future_pages and not request.options.include_future_pages
            await Outbox().add(
                uow,
                actor,
                PublicationUpdated(
                    publication_id=publication.id,
                    request_id=request.id,
                    document_id=publication.document_id,
                    future_pages_on=future_on,
                ),
            )
            await AuditLog().append(
                uow,
                actor,
                AuditOperation.PUBLICATION_UPDATED,
                "publication",
                publication.id,
                {
                    "request_id": str(request.id),
                    "document_id": str(publication.document_id),
                    "state": publication.state.value,
                    "fields": sorted(changed),
                    **({"expires_at": _json(merged.expires_at)} if "expires_at" in changed else {}),
                },
            )
        return True
