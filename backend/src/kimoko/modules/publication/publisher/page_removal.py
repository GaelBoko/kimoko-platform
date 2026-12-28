"""One archived page taken out of every publication that shows it (E12.3, ADR 0087): the body of
`publication.on_consent_revoked` and of `publication.on_page_withdrawn` (H-02, E12.4b2): with a
`notice`, the public page becomes the notice of its withdrawal at the same number
(`public_zone.write_notice`) instead of going.

The page is not modified (INV-1): only its copies in the publications go. Under the
organisation's publisher lock taken shared (ADR 0073), for each `published` or `suspended`
publication that still shows the page, the request then the publication locked (`FOR UPDATE`,
the order of the publisher, ADR 0080), the page read again (a replay finds it removed and stops):

1. a `published` publication: `pub` (one public transaction) loses the page, its blocks and its
   search entry, no notice takes its number, the erratum links follow, the page count and the OAI
   datestamp move on (`public_zone.remove_page`); then every object under
   `{organization_id}/{publication_id}/{publication_page_id}/` in the bucket `public` goes. A
   `suspended` publication has no public copy: the resumption makes the recorded copy again, which
   leaves the removed page out (`recorded`).
2. private, in the handler's transaction: `publication_page.withdrawn_at`, `deleted_at` on its
   files (the records and hashes stay, H-23), the `PAGE_REMOVED` entry and the journal
   (identifiers and the cause, never a person nor content: INV-6);
3. a publication left without any page is withdrawn by the system (`withdraw_emptied`), which
   sends `PublicationWithdrawn`: its remaining public rows go with `publication.unpublish`;
4. the cache forgets the publication.

The public writes come before the private commit: a failure rolls the private rows back and the
job is retried; each public step is idempotent. A removed page is never added again (the future
pages count it as published, `published_pages`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.hashing import JsonValue
from kimoko.modules.documents.api import read_publication_source
from kimoko.modules.identity.api import organization_brief
from kimoko.modules.publication.domain.publication_state import PublicationState, is_public
from kimoko.modules.publication.publisher.assembly import assemble_notice
from kimoko.modules.publication.publisher.repositories import private_writes, public_zone
from kimoko.modules.publication.publisher.rows import PubNotice
from kimoko.modules.publication.publisher.zone import PublicZone
from kimoko.modules.publication.repositories import publications, requests
from kimoko.modules.publication.services.lifecycle import withdraw_emptied

__all__ = ["PageRemoved", "remove_page_from_publications"]


@dataclass(frozen=True, slots=True)
class PageRemoved:
    publication_id: UUID
    number: int
    state: PublicationState
    deleted_objects: int
    publication_withdrawn: bool


async def remove_page_from_publications(
    uow: UnitOfWork,
    zone: PublicZone,
    actor: AuditActor,
    *,
    organization_id: UUID,
    page_id: UUID,
    cause: str,
    details: Mapping[str, JsonValue],
    notice: str | None = None,
) -> list[PageRemoved]:
    """The publications the page was removed from (none on a replay). `cause` is a code
    (`consent_revoked`, `page_withdrawn`); `details` adds identifiers to the history and the
    journal; `notice` (a withdrawal) is shown at the number of the page."""
    org = organization_id
    await private_writes.lock_publisher(uow.session, org, exclusive=False)
    removed: list[PageRemoved] = []
    for publication_id in await private_writes.publications_holding(uow.session, org, page_id):
        done = await _remove_one(
            uow, zone, actor, org, publication_id, page_id, cause, details, notice
        )
        if done is not None:
            removed.append(done)
    return removed


async def _remove_one(
    uow: UnitOfWork,
    zone: PublicZone,
    actor: AuditActor,
    org: UUID,
    publication_id: UUID,
    page_id: UUID,
    cause: str,
    details: Mapping[str, JsonValue],
    notice: str | None,
) -> PageRemoved | None:
    found = await publications.read_publication(uow.session, org, publication_id)
    if found is None:
        return None
    request = await requests.read(uow.session, org, found.request_id, lock=True)
    publication = await publications.read_publication(uow.session, org, publication_id, lock=True)
    if request is None or publication is None or publication.state not in _SHOWING:
        return None  # ended meanwhile: `publication.unpublish` deletes its copy
    held = await private_writes.held_page(uow.session, org, publication_id, page_id)
    if held is None:
        return None  # a replay
    now = clock.now()
    deleted = 0
    if is_public(publication.state):
        if notice is None:
            async with zone.transaction() as session:
                await public_zone.remove_page(session, publication_id, held.id, held.number, at=now)
        else:
            made = await _notice(uow, org, found.document_id, page_id, held.id, request, notice)
            async with zone.transaction() as session:
                await public_zone.write_notice(session, publication_id, made, at=now)
        keys = await zone.bucket.list_keys(f"{org}/{publication_id}/{held.id}/")
        for key in keys:
            await zone.bucket.delete(key)
        deleted = len(keys)
    await private_writes.mark_page_removed(uow.session, org, held.id, at=now)
    entry: dict[str, JsonValue] = {
        "page_id": str(page_id),
        "number": held.number,
        "cause": cause,
        **details,
    }
    await private_writes.insert_page_removed(
        uow.session,
        organization_id=org,
        request_id=request.id,
        publication_id=publication_id,
        details=entry,
        at=now,
    )
    await AuditLog().append(
        uow,
        actor,
        AuditOperation.PUBLICATION_PAGE_REMOVED,
        "publication",
        publication_id,
        {
            "request_id": str(request.id),
            "state": publication.state.value,
            "files": deleted,
            **entry,
        },
    )
    emptied = await private_writes.live_page_count(uow.session, org, publication_id) == 0
    withdrawn = False
    if emptied:
        withdrawn = await withdraw_emptied(uow, actor, org, publication_id, cause=cause) is not None
    if is_public(publication.state):
        await zone.purger.purge(publication_id)  # never fails the removal (ADR 0071)
    return PageRemoved(publication_id, held.number, publication.state, deleted, withdrawn)


_SHOWING = frozenset({PublicationState.PUBLISHED, PublicationState.SUSPENDED})


async def _notice(
    uow: UnitOfWork,
    org: UUID,
    document_id: UUID,
    page_id: UUID,
    publication_page_id: UUID,
    request: requests.RequestRecord,
    notice: str,
) -> PubNotice:
    source = await read_publication_source(uow, org, document_id, [page_id])
    organization = await organization_brief(uow, org)
    if source is None or not source.pages or organization is None:
        raise RuntimeError("the source of a withdrawn page is missing")
    return assemble_notice(
        source.pages[0].page,
        publication_page_id,
        organization,
        source.document,
        request.options,
        notice,
    )
