"""Event handlers of module `publication` (ARCH-02), loaded by every worker through `blueprint`.

`publication.on_authorized` and `publication.on_recheck_requested` (E10.3b) fill the run of checks
that `authorize` or `recheck` opened, then move the request out of `checking`. They run on
`default`: the rules of E10.3a read the database only. The rules that need tools (E10.3c) will
say where they run.
"""

from __future__ import annotations

import procrastinate

from kimoko.core.db import UnitOfWork
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.modules.publication.events import PublicationAuthorized, PublicationRecheckRequested
from kimoko.modules.publication.services.campaigns import complete_campaign

blueprint = procrastinate.Blueprint()


@event_handler(blueprint, PublicationAuthorized, name="publication.on_authorized", queue="default")
async def on_authorized(uow: UnitOfWork, received: ReceivedEvent[PublicationAuthorized]) -> None:
    assert received.organization_id is not None  # a request belongs to an organisation
    await complete_campaign(
        uow,
        received.actor,
        received.organization_id,
        received.event.request_id,
        received.event.run_id,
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
    )
