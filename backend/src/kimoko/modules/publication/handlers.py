"""Event handlers of module `publication` (ARCH-02), loaded by every worker through `blueprint`.

`publication.on_authorized` and `publication.on_recheck_requested` (E10.3b) fill the run of checks
that `authorize` or `recheck` opened, then move the request out of `checking`. They run on
`default`: that worker holds the private store and the key service, so the rules that read the
decrypted files (E10.3c2, ADR 0063) run there, through the seal verification of `archiving`. The
publisher (E11) replays them on the public copy.

`publication.on_page_archived` and `publication.on_publication_published` (E11.7a, ADR 0079) run
the campaign of each future page of a publication « document entier » (R15, H-03): the page just
archived, and the pages archived while the request was checked, which the publisher left out
(INV-11). Also on `default`, for the same rules on files.

`publication.on_publication_resumed` (E12.1b, ADR 0084) catches up, on resumption after a
suspension, the future pages left aside meanwhile: those already ready are announced again, then
the pages archived during the suspension get their campaign.

`publication.on_publication_updated` (E12.1c2, ADR 0085) does the same catch-up when a change of
the options turned the future pages on (H-03): nothing otherwise.

`publication.on_page_recheck_requested` (E11.7c, ADR 0081) fills the campaign a person opened for
a blocked future page; the page then follows its outcome like any future page.
"""

from __future__ import annotations

import procrastinate

from kimoko.core.db import UnitOfWork
from kimoko.core.events import DomainEvent
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.modules.archiving.api import PageArchived, SealVerification
from kimoko.modules.publication.events import (
    PublicationAuthorized,
    PublicationPageRecheckRequested,
    PublicationPublished,
    PublicationRecheckRequested,
    PublicationResumed,
    PublicationUpdated,
)
from kimoko.modules.publication.services.campaigns import PageExaminer, complete_campaign
from kimoko.modules.publication.services.future_pages import (
    announce_ready_pages,
    check_future_pages,
    fill_page_recheck,
)
from kimoko.modules.storage.api import key_provider, object_store

blueprint = procrastinate.Blueprint()


def _examiner[E: DomainEvent](received: ReceivedEvent[E]) -> PageExaminer | None:
    """None without settings: the rules on files then answer `skipped` (INV-11)."""
    settings = received.resources.settings
    if settings is None:
        return None
    return SealVerification(object_store(settings), key_provider(settings))


@event_handler(blueprint, PublicationAuthorized, name="publication.on_authorized", queue="default")
async def on_authorized(uow: UnitOfWork, received: ReceivedEvent[PublicationAuthorized]) -> None:
    assert received.organization_id is not None  # a request belongs to an organisation
    await complete_campaign(
        uow,
        received.actor,
        received.organization_id,
        received.event.request_id,
        received.event.run_id,
        examiner=_examiner(received),
    )


@event_handler(
    blueprint,
    PublicationRecheckRequested,
    name="publication.on_recheck_requested",
    queue="default",
)
async def on_recheck_requested(
    uow: UnitOfWork, received: ReceivedEvent[PublicationRecheckRequested]
) -> None:
    assert received.organization_id is not None
    await complete_campaign(
        uow,
        received.actor,
        received.organization_id,
        received.event.request_id,
        received.event.run_id,
        examiner=_examiner(received),
    )


@event_handler(blueprint, PageArchived, name="publication.on_page_archived", queue="default")
async def on_page_archived(uow: UnitOfWork, received: ReceivedEvent[PageArchived]) -> None:
    assert received.organization_id is not None  # a page belongs to an organisation
    await check_future_pages(
        uow, received.organization_id, received.event.document_id, examiner=_examiner(received)
    )


@event_handler(
    blueprint, PublicationPublished, name="publication.on_publication_published", queue="default"
)
async def on_publication_published(
    uow: UnitOfWork, received: ReceivedEvent[PublicationPublished]
) -> None:
    """The pages archived while the request was checked: left out by the publisher (INV-11),
    their `PageArchived` came while the request was not `published` yet."""
    assert received.organization_id is not None
    await check_future_pages(
        uow, received.organization_id, received.event.document_id, examiner=_examiner(received)
    )


@event_handler(
    blueprint, PublicationResumed, name="publication.on_publication_resumed", queue="default"
)
async def on_publication_resumed(
    uow: UnitOfWork, received: ReceivedEvent[PublicationResumed]
) -> None:
    """First the pages whose campaign was ready during the suspension (the publisher skipped
    them), then the campaigns of the pages archived meanwhile (each announces its own)."""
    assert received.organization_id is not None
    event = received.event
    await announce_ready_pages(
        uow,
        received.organization_id,
        request_id=event.request_id,
        publication_id=event.publication_id,
    )
    await check_future_pages(
        uow, received.organization_id, event.document_id, examiner=_examiner(received)
    )


@event_handler(
    blueprint, PublicationUpdated, name="publication.on_publication_updated", queue="default"
)
async def on_publication_updated(
    uow: UnitOfWork, received: ReceivedEvent[PublicationUpdated]
) -> None:
    """The future pages just turned on: those left aside while they were off are caught up, as on
    resumption (the ready ones announced again, the others get their campaign)."""
    assert received.organization_id is not None
    event = received.event
    if not event.future_pages_on:
        return
    await announce_ready_pages(
        uow,
        received.organization_id,
        request_id=event.request_id,
        publication_id=event.publication_id,
    )
    await check_future_pages(
        uow, received.organization_id, event.document_id, examiner=_examiner(received)
    )


@event_handler(
    blueprint,
    PublicationPageRecheckRequested,
    name="publication.on_page_recheck_requested",
    queue="default",
)
async def on_page_recheck_requested(
    uow: UnitOfWork, received: ReceivedEvent[PublicationPageRecheckRequested]
) -> None:
    assert received.organization_id is not None
    event = received.event
    await fill_page_recheck(
        uow,
        received.organization_id,
        request_id=event.request_id,
        publication_id=event.publication_id,
        page_id=event.page_id,
        run_id=event.run_id,
        examiner=_examiner(received),
    )
