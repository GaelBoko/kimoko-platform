"""Event handlers of module `ingestion` (ARCH-02), loaded by every worker through `blueprint`.

`ingestion.verify_upload` (queue `ingest`, i.e. `worker-ingest`) checks a finished upload and
re-writes it encrypted (E3.3c; `services.verification`), then announces `UploadVerified`.
`ingestion.scan_upload` runs the antivirus on it (E3.4; `services.scan`).
"""

from __future__ import annotations

import procrastinate

from kimoko.core.config import WorkerSettings
from kimoko.core.db import UnitOfWork
from kimoko.core.events import Outbox
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.modules.ingestion.events import UploadCompleted, UploadVerified
from kimoko.modules.ingestion.providers.clamd import ClamdScanner
from kimoko.modules.ingestion.services.scan import UploadScanner
from kimoko.modules.ingestion.services.verification import UploadVerifier
from kimoko.modules.storage.api import (
    OrganizationKeys,
    ScanState,
    key_provider,
    object_store,
)

blueprint = procrastinate.Blueprint()


def _settings(
    received: ReceivedEvent[UploadCompleted] | ReceivedEvent[UploadVerified],
) -> WorkerSettings:
    settings = received.resources.settings
    if settings is None:
        raise RuntimeError("ingestion handlers run on a worker with storage settings")
    assert received.organization_id is not None  # an upload belongs to an organisation
    return settings


@event_handler(blueprint, UploadCompleted, name="ingestion.verify_upload", queue="ingest")
async def verify_upload(uow: UnitOfWork, received: ReceivedEvent[UploadCompleted]) -> None:
    settings = _settings(received)
    assert received.organization_id is not None
    verifier = UploadVerifier(object_store(settings), OrganizationKeys(key_provider(settings)))
    state = await verifier.verify(uow, received.organization_id, received.event.upload_id)
    if state is ScanState.SCANNING:  # a refused file goes no further
        await Outbox().add(uow, received.actor, UploadVerified(upload_id=received.event.upload_id))


@event_handler(blueprint, UploadVerified, name="ingestion.scan_upload", queue="ingest")
async def scan_upload(uow: UnitOfWork, received: ReceivedEvent[UploadVerified]) -> None:
    settings = _settings(received)
    assert received.organization_id is not None
    if settings.clamav_host is None or settings.clamav_port is None:
        raise RuntimeError("ingestion.scan_upload needs CLAMAV_HOST and CLAMAV_PORT")
    scanner = UploadScanner(
        object_store(settings),
        OrganizationKeys(key_provider(settings)),
        ClamdScanner(settings.clamav_host, settings.clamav_port),
    )
    await scanner.scan(uow, received.organization_id, received.event.upload_id)
