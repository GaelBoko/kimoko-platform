"""The public copy of a publication that is no longer `published` deleted (H-23, API-17, INV-3;
E12.1a, ADR 0083): the handlers of `PublicationWithdrawn` and `PublicationExpired`.

The handler follows the private state of the moment, not the event: under the organisation's
publisher lock taken shared (ADR 0073), the publication locked (`FOR UPDATE`, so a future page
being added waits or finds it ended), nothing happens while it is `published`. Otherwise:

1. `pub` (one public transaction): pages, blocks and search entries go, the publication stays
   inactive, its OAI record is marked deleted (`public_zone.withdraw_publication`);
2. every object under `{organization_id}/{publication_id}/` in the bucket `public` is deleted;
3. for a `withdrawn` or `expired` publication, `deleted_at` on its private file records (they stay,
   with their hashes: H-23);
4. the cache forgets the publication.

Each step is idempotent: a replay, or a job retried after a failure, ends in the same state. The
archived pages and the bucket `archive` are never read nor touched (INV-1).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.core import clock
from kimoko.core.db import UnitOfWork
from kimoko.modules.publication.domain.publication_state import (
    ENDED_STATES,
    PublicationState,
    is_public,
)
from kimoko.modules.publication.publisher.repositories import private_writes, public_zone
from kimoko.modules.publication.publisher.zone import PublicZone
from kimoko.modules.publication.repositories import publications

__all__ = ["PublicCopyCleared", "clear_public_copy"]


@dataclass(frozen=True, slots=True)
class PublicCopyCleared:
    publication_id: UUID
    state: PublicationState
    deleted_objects: int
    marked_files: int


async def clear_public_copy(
    uow: UnitOfWork, zone: PublicZone, *, organization_id: UUID, publication_id: UUID
) -> PublicCopyCleared | None:
    """None while the publication is `published` (or unknown): its copy stays."""
    org = organization_id
    await private_writes.lock_publisher(uow.session, org, exclusive=False)
    publication = await publications.read_publication(uow.session, org, publication_id, lock=True)
    if publication is None or is_public(publication.state):
        return None
    now = clock.now()
    async with zone.transaction() as session:
        await public_zone.withdraw_publication(session, publication_id, at=now)
    keys = await zone.bucket.list_keys(f"{org}/{publication_id}/")
    for key in keys:
        await zone.bucket.delete(key)
    marked = 0
    if publication.state in ENDED_STATES:
        marked = await private_writes.mark_files_deleted(uow.session, org, publication_id, at=now)
    await zone.purger.purge(publication_id)
    return PublicCopyCleared(publication_id, publication.state, len(keys), marked)
