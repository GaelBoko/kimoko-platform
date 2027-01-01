"""Event handlers of module `archiving` (ARCH-02), loaded by every worker through `blueprint`.

`archiving.on_import_converted` and `archiving.on_import_conversion_failed` (E7.2c) apply the result
of `ingestion.convert_import` to the import (`services.import_results`). `ImportConverted` and
`ImportConversionFailed` belong to `ingestion`, a sibling layer: they are looked up by name in the
event registry, as `ingestion` does for `PageArchived`.

`archiving.on_seal_verification_requested` (E5.8) runs on `fixity`, served by `worker-default`,
which holds the private store and the key service.

`archiving.on_export_requested` (E13.4b, ADR 0093) builds the package of an export, on the same
queue for the same reason.

`archiving.on_page_withdrawn` (E13.4b2) revokes the ready exports of the document (H-02, C11), on
`default`: it never waits behind a long build.
"""

from __future__ import annotations

from importlib import metadata
from uuid import UUID

import procrastinate

from kimoko.core.db import UnitOfWork
from kimoko.core.events import DomainEvent, event_class
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.core.jobs import JobResources
from kimoko.core.security.access import PolicyRegistry
from kimoko.modules.archiving.events import (
    ExportRequested,
    ImportAccepted,
    PageWithdrawn,
    SealVerificationRequested,
)
from kimoko.modules.archiving.policies import register_policies
from kimoko.modules.archiving.providers.verapdf_validator import VeraPdfValidator
from kimoko.modules.archiving.providers.weasyprint_renderer import WeasyPrintRenderer
from kimoko.modules.archiving.services.export_build import ExportBuilder
from kimoko.modules.archiving.services.export_end import ExportEnd
from kimoko.modules.archiving.services.import_acceptance import ImportAcceptance
from kimoko.modules.archiving.services.import_results import ImportConversionResults
from kimoko.modules.archiving.services.preview import PageArchiveService
from kimoko.modules.archiving.services.sealing import PageSealer
from kimoko.modules.archiving.services.verification import SealVerification
from kimoko.modules.documents.api import register_policies as register_documents_policies
from kimoko.modules.storage.api import (
    FileDownloads,
    OrganizationKeys,
    key_provider,
    object_store,
)

blueprint = procrastinate.Blueprint()

# What archiving a page needs (WeasyPrint pool, veraPDF): built on first use and kept for the life
# of the worker, like the pool of the API.
_PAGE_WORKERS = 1
_PAGE_TIMEOUT_SECONDS = 60  # the API answers within 10 s; a job can wait longer
_PAGE_MAX_BYTES = 50 * 1024 * 1024  # as `archive_max_page_bytes` of the API
_acceptance: ImportAcceptance | None = None


def _import_acceptance(job_resources: JobResources) -> ImportAcceptance:
    global _acceptance
    settings = job_resources.settings
    if settings is None:
        raise RuntimeError("pages are archived by a worker with storage and key access")
    if _acceptance is None:
        store = object_store(settings)
        provider = key_provider(settings)
        registry = PolicyRegistry()
        register_documents_policies(registry)
        pages = PageArchiveService(
            job_resources.sessions,
            store=store,
            keys=OrganizationKeys(provider),
            downloads=FileDownloads(store, OrganizationKeys(provider)),
            renderer=WeasyPrintRenderer(
                workers=_PAGE_WORKERS, timeout_seconds=_PAGE_TIMEOUT_SECONDS
            ),
            validator=VeraPdfValidator(concurrency=_PAGE_WORKERS),
            tokens=None,
            sealer=PageSealer(
                store=store,
                provider=provider,
                software_version=metadata.version("kimoko"),
                renderer=f"weasyprint-{metadata.version('weasyprint')}",
            ),
            max_page_bytes=_PAGE_MAX_BYTES,
            timeout_seconds=_PAGE_TIMEOUT_SECONDS,
        )
        _acceptance = ImportAcceptance(job_resources.sessions, pages, registry)
    return _acceptance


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


@event_handler(blueprint, ExportRequested, name="archiving.on_export_requested", queue="fixity")
async def on_export_requested(uow: UnitOfWork, received: ReceivedEvent[ExportRequested]) -> None:
    settings = received.resources.settings
    if settings is None or received.organization_id is None:
        raise RuntimeError("an export is built in an organisation, by a worker with storage")
    registry = PolicyRegistry()
    register_documents_policies(registry)
    register_policies(registry)
    builder = ExportBuilder(
        object_store(settings),
        key_provider(settings),
        registry,
        software_version=metadata.version("kimoko"),
    )
    await builder.build(
        uow,
        received.actor,
        received.organization_id,
        received.event.export_id,
        second_factor=received.event.second_factor,
    )


@event_handler(blueprint, PageWithdrawn, name="archiving.on_page_withdrawn", queue="default")
async def on_page_withdrawn(uow: UnitOfWork, received: ReceivedEvent[PageWithdrawn]) -> None:
    settings = received.resources.settings
    if settings is None or received.organization_id is None:
        raise RuntimeError("exports are revoked in an organisation, by a worker with storage")
    await ExportEnd(received.resources.sessions, object_store(settings)).revoke(
        uow,
        received.organization_id,
        received.event.document_id,
        page_id=received.event.page_id,
        withdrawal_id=received.event.withdrawal_id,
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


@event_handler(blueprint, ImportAccepted, name="archiving.on_import_accepted", queue="default")
async def on_import_accepted(uow: UnitOfWork, received: ReceivedEvent[ImportAccepted]) -> None:
    """Archive the pages of an accepted import, one transaction each (API-15, R12). The claim of
    the event commits at the end: a job that dies halfway runs again and resumes."""
    assert received.organization_id is not None  # an import belongs to an organisation
    await _import_acceptance(received.resources).run(
        received.organization_id, received.event.imported_file_id
    )
