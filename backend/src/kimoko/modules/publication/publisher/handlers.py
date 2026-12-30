"""Event handlers of the publisher (ARCH-02), on the queue `publication` (E11.3b, ADR 0072).

Outside `publication/handlers.py` because only the publisher and the entry points may import the
publisher (`publisher-only`): `worker.EXTRA_HANDLERS` loads this module.

`publication.generate_public_copy` (E11.3b3) publishes a request that became `ready`
(`PublicationReady`). It runs in `worker-publisher` only: the public zone and its settings (the
private store and the key service, to read the archived files) are required; without them the job
fails and stays visible instead of publishing nothing in silence.

`publication.add_future_page` (E11.7b, ADR 0080) adds to its publication online a future page
whose own campaign is ready (`PublicationPageReady`, R15, H-03), with the same requirements.

`publication.unpublish` and `publication.unpublish_expired` (E12.1a, ADR 0083) delete the public
copy of a publication withdrawn (`PublicationWithdrawn`) or expired (`PublicationExpired`), H-23;
they need the public zone only. Two task names, one body: a handler takes a single event type.

`publication.unpublish_suspended` (E12.1b, ADR 0084) does the same on `PublicationSuspended`: the
public copy goes, the private file records keep a null `deleted_at` (the state is not an end).
`publication.republish` makes the recorded copy again on `PublicationResumed` (`publisher
rebuild` for one publication); it needs the settings of `worker-publisher`, like publishing.

`publication.update_public_options` (E12.1c2, ADR 0085) writes the options changed in the private
zone on the public row of a publication online (`PublicationUpdated`); the public zone only.

`publication.collect_incoming_reports` (E12.2a, ADR 0086) is periodic: every 5 minutes it files
the visitors' reports of `pub.incoming_report` for their organisation (`publisher/reports.py`).

`publication.on_page_withdrawn` (E12.4b2, ADR 0090) shows the notice of a withdrawn page at its
number in every publication online (`PageWithdrawn`, H-02) and marks « Non sourcé » the public
blocks whose only source it was (decision C); the public zone only.

`publication.on_consent_revoked` (E12.3, ADR 0087) takes the page a revoked consent covered out of
every publication that shows it (`ConsentRevoked`, H-11, INV-12): the whole page, even for a
consent on one block; it needs the public zone only.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from urllib.parse import urlsplit
from uuid import UUID

import procrastinate
import structlog

from kimoko.core.audit import AuditActor
from kimoko.core.config import PublisherSettings
from kimoko.core.db import UnitOfWork
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.core.jobs import resources
from kimoko.modules.archiving.api import PageWithdrawn, SealVerification
from kimoko.modules.ingestion.api import read_word_positions
from kimoko.modules.provenance.api import ConsentRevoked
from kimoko.modules.publication.events import (
    PublicationExpired,
    PublicationPageReady,
    PublicationReady,
    PublicationResumed,
    PublicationSuspended,
    PublicationUpdated,
    PublicationWithdrawn,
)
from kimoko.modules.publication.providers.public_copy_maker import PublicCopyMaker
from kimoko.modules.publication.publisher.ending import clear_public_copy
from kimoko.modules.publication.publisher.future_pages import add_future_page
from kimoko.modules.publication.publisher.options import update_public_options
from kimoko.modules.publication.publisher.page_removal import remove_page_from_publications
from kimoko.modules.publication.publisher.rebuild import republish_publication
from kimoko.modules.publication.publisher.reports import collect_incoming_reports
from kimoko.modules.publication.publisher.service import (
    PublishTools,
    WordPositionsReader,
    publish_ready_request,
)
from kimoko.modules.publication.publisher.withdrawn_page import show_page_withdrawn
from kimoko.modules.publication.publisher.zone import PublicZone
from kimoko.modules.storage.api import (
    KeyProvider,
    ObjectStore,
    OrganizationKeys,
    key_provider,
    object_store,
)

__all__ = [
    "add_page",
    "blueprint",
    "collect_reports",
    "generate_public_copy",
    "on_consent_revoked",
    "on_page_withdrawn",
    "publish_tools",
    "republish",
    "unpublish",
    "unpublish_expired",
    "unpublish_suspended",
    "update_options",
]

blueprint = procrastinate.Blueprint()
_log = structlog.get_logger(__name__)
CONSENT_REVOCATION_ACTOR = AuditActor.system_actor("system:consent-revocation")
PAGE_WITHDRAWAL_ACTOR = AuditActor.system_actor("system:page-withdrawal")


def _positions_reader(store: ObjectStore, provider: KeyProvider) -> WordPositionsReader:
    async def read(
        uow: UnitOfWork, organization_id: UUID, page_ids: Sequence[UUID]
    ) -> Mapping[UUID, Mapping[str, object]]:
        return await read_word_positions(uow, store, provider, organization_id, page_ids)

    return read


def publish_tools(settings: PublisherSettings, maker: PublicCopyMaker) -> PublishTools:
    """The tools of the publisher from its settings: shared by the handler and `publisher
    rebuild` (E11.3c), so both make the same files."""
    store, provider = object_store(settings), key_provider(settings)
    host = urlsplit(str(settings.kimoko_public_url)).hostname
    if not host:
        raise RuntimeError("KIMOKO_PUBLIC_URL has no host")
    return PublishTools(
        maker=maker,
        archived=SealVerification(store, provider),
        word_positions=_positions_reader(store, provider),
        oai_domain=host,
        portal_url=str(settings.kimoko_public_url),
    )


@event_handler(
    blueprint, PublicationReady, name="publication.generate_public_copy", queue="publication"
)
async def generate_public_copy(uow: UnitOfWork, received: ReceivedEvent[PublicationReady]) -> None:
    assert received.organization_id is not None  # a request belongs to an organisation
    zone = received.resources.public_zone
    if not isinstance(zone, PublicZone) or zone.settings is None:
        raise RuntimeError("publication.generate_public_copy runs in worker-publisher only")
    maker = PublicCopyMaker()
    try:
        outcome = await publish_ready_request(
            uow,
            zone,
            publish_tools(zone.settings, maker),
            organization_id=received.organization_id,
            request_id=received.event.request_id,
            run_id=received.event.run_id,
        )
    finally:
        maker.close()
    _log.info(
        "publication_published" if outcome else "publication_skipped",
        request_id=str(received.event.request_id),
        publication_id=str(outcome.publication_id) if outcome else None,
    )


@event_handler(
    blueprint, PublicationPageReady, name="publication.add_future_page", queue="publication"
)
async def add_page(uow: UnitOfWork, received: ReceivedEvent[PublicationPageReady]) -> None:
    assert received.organization_id is not None  # a request belongs to an organisation
    zone = received.resources.public_zone
    if not isinstance(zone, PublicZone) or zone.settings is None:
        raise RuntimeError("publication.add_future_page runs in worker-publisher only")
    event = received.event
    maker = PublicCopyMaker()
    try:
        added = await add_future_page(
            uow,
            zone,
            publish_tools(zone.settings, maker),
            organization_id=received.organization_id,
            request_id=event.request_id,
            publication_id=event.publication_id,
            page_id=event.page_id,
            run_id=event.run_id,
        )
    finally:
        maker.close()
    _log.info(
        "publication_page_added" if added else "publication_page_skipped",
        publication_id=str(event.publication_id),
        page_id=str(event.page_id),
    )


async def _unpublish(
    uow: UnitOfWork, organization_id: UUID | None, publication_id: UUID, name: str, zone: object
) -> None:
    assert organization_id is not None  # a publication belongs to an organisation
    if not isinstance(zone, PublicZone):
        raise RuntimeError(f"{name} runs in worker-publisher only")
    cleared = await clear_public_copy(
        uow, zone, organization_id=organization_id, publication_id=publication_id
    )
    _log.info(
        "publication_copy_cleared" if cleared else "publication_copy_kept",
        publication_id=str(publication_id),
        deleted_objects=cleared.deleted_objects if cleared else 0,
    )


@event_handler(blueprint, PublicationWithdrawn, name="publication.unpublish", queue="publication")
async def unpublish(uow: UnitOfWork, received: ReceivedEvent[PublicationWithdrawn]) -> None:
    await _unpublish(
        uow,
        received.organization_id,
        received.event.publication_id,
        "publication.unpublish",
        received.resources.public_zone,
    )


@event_handler(
    blueprint, PublicationExpired, name="publication.unpublish_expired", queue="publication"
)
async def unpublish_expired(uow: UnitOfWork, received: ReceivedEvent[PublicationExpired]) -> None:
    await _unpublish(
        uow,
        received.organization_id,
        received.event.publication_id,
        "publication.unpublish_expired",
        received.resources.public_zone,
    )


@event_handler(
    blueprint, PublicationSuspended, name="publication.unpublish_suspended", queue="publication"
)
async def unpublish_suspended(
    uow: UnitOfWork, received: ReceivedEvent[PublicationSuspended]
) -> None:
    await _unpublish(
        uow,
        received.organization_id,
        received.event.publication_id,
        "publication.unpublish_suspended",
        received.resources.public_zone,
    )


@event_handler(blueprint, PublicationResumed, name="publication.republish", queue="publication")
async def republish(uow: UnitOfWork, received: ReceivedEvent[PublicationResumed]) -> None:
    assert received.organization_id is not None  # a publication belongs to an organisation
    zone = received.resources.public_zone
    if not isinstance(zone, PublicZone) or zone.settings is None:
        raise RuntimeError("publication.republish runs in worker-publisher only")
    publication_id = received.event.publication_id
    maker = PublicCopyMaker()
    try:
        made = await republish_publication(
            uow, zone, publish_tools(zone.settings, maker), received.organization_id, publication_id
        )
    finally:
        maker.close()
    _log.info(
        "publication_republished" if made else "publication_republish_skipped",
        publication_id=str(publication_id),
    )


@event_handler(
    blueprint, ConsentRevoked, name="publication.on_consent_revoked", queue="publication"
)
async def on_consent_revoked(uow: UnitOfWork, received: ReceivedEvent[ConsentRevoked]) -> None:
    assert received.organization_id is not None  # a consent belongs to an organisation
    zone = received.resources.public_zone
    if not isinstance(zone, PublicZone):
        raise RuntimeError("publication.on_consent_revoked runs in worker-publisher only")
    event = received.event
    removed = await remove_page_from_publications(
        uow,
        zone,
        CONSENT_REVOCATION_ACTOR,
        organization_id=received.organization_id,
        page_id=event.page_id,
        cause="consent_revoked",
        details={"consent_id": str(event.consent_id)},
    )
    _log.info(
        "publication_page_removed" if removed else "publication_page_kept",
        page_id=str(event.page_id),
        publications=len(removed),
        withdrawn=sum(item.publication_withdrawn for item in removed),
    )


@event_handler(blueprint, PageWithdrawn, name="publication.on_page_withdrawn", queue="publication")
async def on_page_withdrawn(uow: UnitOfWork, received: ReceivedEvent[PageWithdrawn]) -> None:
    assert received.organization_id is not None  # a page belongs to an organisation
    zone = received.resources.public_zone
    if not isinstance(zone, PublicZone):
        raise RuntimeError("publication.on_page_withdrawn runs in worker-publisher only")
    event = received.event
    shown = await show_page_withdrawn(
        uow,
        zone,
        PAGE_WITHDRAWAL_ACTOR,
        organization_id=received.organization_id,
        page_id=event.page_id,
        withdrawal_id=event.withdrawal_id,
    )
    _log.info(
        "publication_page_withdrawn",
        page_id=str(event.page_id),
        publications=len(shown.removed),
        withdrawn=sum(item.publication_withdrawn for item in shown.removed),
        unsourced_blocks=shown.unsourced_blocks,
    )


@event_handler(
    blueprint, PublicationUpdated, name="publication.update_public_options", queue="publication"
)
async def update_options(uow: UnitOfWork, received: ReceivedEvent[PublicationUpdated]) -> None:
    assert received.organization_id is not None  # a publication belongs to an organisation
    zone = received.resources.public_zone
    if not isinstance(zone, PublicZone):
        raise RuntimeError("publication.update_public_options runs in worker-publisher only")
    publication_id = received.event.publication_id
    updated = await update_public_options(
        uow, zone, organization_id=received.organization_id, publication_id=publication_id
    )
    _log.info(
        "publication_options_published" if updated else "publication_options_kept_private",
        publication_id=str(publication_id),
    )


# Every 5 minutes, on the publisher's queue (DEPLOYMENT.md §19; E12.2a, ADR 0086): the visitors'
# reports leave the public zone for the queue of their organisation (`publisher/reports.py`).
@blueprint.periodic(cron="*/5 * * * *")
@blueprint.task(
    name="publication.collect_incoming_reports",
    queue="publication",
    pass_context=True,
    lock="publication.collect_incoming_reports",
)
async def collect_reports(context: procrastinate.JobContext, timestamp: int) -> None:
    found = resources(context)
    zone = found.public_zone
    if not isinstance(zone, PublicZone) or zone.settings is None:
        raise RuntimeError("publication.collect_incoming_reports runs in worker-publisher only")
    await collect_incoming_reports(
        found.sessions, zone, OrganizationKeys(key_provider(zone.settings))
    )
