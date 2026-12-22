"""Event handlers of module `publication` (ARCH-02), loaded by every worker through `blueprint`.

`publication.on_authorized` and `publication.on_recheck_requested` (E10.3b) fill the run of checks
that `authorize` or `recheck` opened, then move the request out of `checking`. They run on
`default`: that worker holds the private store and the key service, so the rules that read the
decrypted files (E10.3c2, ADR 0063) run there, through the seal verification of `archiving`. The
publisher (E11) replays them on the public copy.
"""

from __future__ import annotations

import procrastinate

from kimoko.core.db import UnitOfWork
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.modules.archiving.api import SealVerification
from kimoko.modules.publication.events import PublicationAuthorized, PublicationRecheckRequested
from kimoko.modules.publication.services.campaigns import PageExaminer, complete_campaign
from kimoko.modules.storage.api import key_provider, object_store

blueprint = procrastinate.Blueprint()


def _examiner(
    received: ReceivedEvent[PublicationAuthorized] | ReceivedEvent[PublicationRecheckRequested],
) -> PageExaminer | None:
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
