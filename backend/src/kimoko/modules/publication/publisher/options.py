"""The public row of a publication follows its options (E12.1c2, ADR 0085, INV-3): the handler
of `PublicationUpdated`.

Like the end of a copy (`ending.py`), it follows the private state of the moment, not the event:
under the organisation's publisher lock taken shared (ADR 0073), the publication locked while
`published` (`FOR UPDATE`). Then `expires_at` and `download_terms` recorded in the private zone
are written on the active `pub.publication` row, and the cache forgets the publication. The files
are not made again: `download_terms` is applied when a file is served, and the OAI-PMH record
carries neither field. A publication suspended meanwhile has no public copy: nothing to do, its
resumption makes the copy again with the options of the moment. Idempotent: a replay writes the
same values.
"""

from __future__ import annotations

from uuid import UUID

from kimoko.core import clock
from kimoko.core.db import UnitOfWork
from kimoko.modules.publication.publisher.repositories import private_writes, public_zone, recorded
from kimoko.modules.publication.publisher.zone import PublicZone

__all__ = ["update_public_options"]


async def update_public_options(
    uow: UnitOfWork, zone: PublicZone, *, organization_id: UUID, publication_id: UUID
) -> bool:
    """True when the public row was updated; False when the publication is not online."""
    org = organization_id
    await private_writes.lock_publisher(uow.session, org, exclusive=False)
    publication = await recorded.lock_published(uow.session, org, publication_id)
    if publication is None:
        return False
    async with zone.transaction() as session:
        updated = await public_zone.update_options(
            session,
            publication_id,
            expires_at=publication.expires_at,
            download_terms=publication.download_terms,
            at=clock.now(),
        )
    if updated:
        await zone.purger.purge(publication_id)
    return updated
