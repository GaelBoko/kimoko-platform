"""Event handlers of module `archiving` (ARCH-02), loaded by every worker through `blueprint`.

`archiving.on_seal_verification_requested` (E5.8) runs on `fixity`, served by `worker-default`,
which holds the private store and the key service.
"""

from __future__ import annotations

import procrastinate

from kimoko.core.db import UnitOfWork
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.modules.archiving.events import SealVerificationRequested
from kimoko.modules.archiving.services.verification import SealVerification
from kimoko.modules.storage.api import key_provider, object_store

blueprint = procrastinate.Blueprint()


@event_handler(
    blueprint,
    SealVerificationRequested,
    name="archiving.on_seal_verification_requested",
    queue="fixity",
)
async def on_seal_verification_requested(
    uow: UnitOfWork, received: ReceivedEvent[SealVerificationRequested]
) -> None:
    settings = received.resources.settings
    if settings is None or received.organization_id is None:
        raise RuntimeError("a seal is verified in an organisation, by a worker with storage")
    await SealVerification(object_store(settings), key_provider(settings)).verify(
        uow,
        received.actor,
        received.organization_id,
        received.event.page_id,
        requested_at=received.occurred_at,
    )
