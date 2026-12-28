"""A withdrawn page in the public zone (H-02, E12.4b2, ADR 0090): the body of
`publication.on_page_withdrawn` (`PageWithdrawn`).

1. Every `published` or `suspended` publication that shows the page loses it as after a revoked
   consent (`page_removal`, E12.3), but a `published` one keeps its number with the public notice
   of the withdrawal in place of its content (`public_zone.write_notice`). The history entry
   `PAGE_REMOVED` carries the cause `page_withdrawn`: `publisher rebuild` and the resumption of a
   suspended publication write the notice again from it (`recorded.recorded_notices`).
2. Decision C of E12.4: a published block whose only sources were the withdrawn page now shows
   « Non sourcé » (INV-8). Nothing private is written: the next copy counts the live sources only
   (`documents.read_publication_source`), the copy online is set here.

The notice is read in `archiving` (`read_withdrawal_notices`), never the reason text nor the
content of the page (INV-6).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.core.audit import AuditActor
from kimoko.core.db import UnitOfWork
from kimoko.modules.archiving.api import read_withdrawal_notices
from kimoko.modules.documents.api import read_blocks_left_unsourced
from kimoko.modules.publication.domain.publication_state import PublicationState
from kimoko.modules.publication.publisher.page_removal import (
    PageRemoved,
    remove_page_from_publications,
)
from kimoko.modules.publication.publisher.repositories import private_writes, public_zone
from kimoko.modules.publication.publisher.zone import PublicZone
from kimoko.modules.publication.repositories import publications

__all__ = ["CAUSE", "WithdrawnPage", "show_page_withdrawn"]

CAUSE = "page_withdrawn"


@dataclass(frozen=True, slots=True)
class WithdrawnPage:
    removed: list[PageRemoved]
    unsourced_blocks: int  # public blocks now « Non sourcé »


async def show_page_withdrawn(
    uow: UnitOfWork,
    zone: PublicZone,
    actor: AuditActor,
    *,
    organization_id: UUID,
    page_id: UUID,
    withdrawal_id: UUID,
) -> WithdrawnPage:
    org = organization_id
    notice = (await read_withdrawal_notices(uow, org, [page_id])).get(page_id)
    if notice is None:
        raise RuntimeError("PageWithdrawn without an executed withdrawal of its page")
    removed = await remove_page_from_publications(
        uow,
        zone,
        actor,
        organization_id=org,
        page_id=page_id,
        cause=CAUSE,
        details={"withdrawal_id": str(withdrawal_id)},
        notice=notice,
    )
    return WithdrawnPage(removed, await _left_unsourced(uow, zone, org, page_id))


async def _left_unsourced(uow: UnitOfWork, zone: PublicZone, org: UUID, page_id: UUID) -> int:
    """Decision C: the public blocks left without a live source, in `published` copies only (a
    suspended one is made again from the private zone on its resumption). Idempotent."""
    marked = 0
    touched: set[UUID] = set()
    for source_page_id, position in await read_blocks_left_unsourced(uow, org, page_id):
        for publication_id in await private_writes.publications_holding(
            uow.session, org, source_page_id
        ):
            publication = await publications.read_publication(uow.session, org, publication_id)
            if publication is None or publication.state is not PublicationState.PUBLISHED:
                continue
            held = await private_writes.held_page(uow.session, org, publication_id, source_page_id)
            if held is None:
                continue
            async with zone.transaction() as session:
                if await public_zone.mark_unsourced(session, held.id, position):
                    marked += 1
                    touched.add(publication_id)
    for publication_id in sorted(touched):
        await zone.purger.purge(publication_id)  # never fails the job (ADR 0071)
    return marked
