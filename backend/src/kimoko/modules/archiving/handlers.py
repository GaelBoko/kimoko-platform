"""Event handlers of module `archiving` (ARCH-02), loaded by every worker through `blueprint`.

`archiving.on_import_converted` and `archiving.on_import_conversion_failed` (E7.2c) apply the result
of `ingestion.convert_import` to the import (`services.import_results`). `ImportConverted` and
`ImportConversionFailed` belong to `ingestion`, a sibling layer: they are looked up by name in the
event registry, as `ingestion` does for `PageArchived`.

`archiving.on_seal_verification_requested` (E5.8) runs on `fixity`, served by `worker-default`,
which holds the private store and the key service.
"""

from __future__ import annotations

from uuid import UUID

import procrastinate

from kimoko.core.db import UnitOfWork
from kimoko.core.events import DomainEvent, event_class
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.modules.archiving.events import SealVerificationRequested
from kimoko.modules.archiving.services.import_results import ImportConversionResults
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


def _ids(value: object) -> tuple[UUID, ...]:
    assert isinstance(value, list)  # the payload of the event: a list of identifiers
    return tuple(UUID(str(item)) for item in value)


@event_handler(
    blueprint, event_class("ImportConverted"), name="archiving.on_import_converted", queue="default"
)
async def on_import_converted(uow: UnitOfWork, received: ReceivedEvent[DomainEvent]) -> None:
    assert received.organization_id is not None  # an import belongs to an organisation
    payload = received.event.payload()
    await ImportConversionResults().converted(
        uow,
        received.actor,
        received.organization_id,
        received.event.aggregate_id,
        rendition_file_id=UUID(str(payload["rendition_file_id"])),
        engine=str(payload["conversion_engine"]),
        page_rendition_file_ids=_ids(payload["page_rendition_file_ids"]),
        page_preview_file_ids=_ids(payload["page_preview_file_ids"]),
    )


@event_handler(
    blueprint,
    event_class("ImportConversionFailed"),
    name="archiving.on_import_conversion_failed",
    queue="default",
)
async def on_import_conversion_failed(
    uow: UnitOfWork, received: ReceivedEvent[DomainEvent]
) -> None:
    assert received.organization_id is not None  # an import belongs to an organisation
    await ImportConversionResults().failed(
        uow,
        received.actor,
        received.organization_id,
        received.event.aggregate_id,
        error_code=str(received.event.payload()["error_code"]),
    )
