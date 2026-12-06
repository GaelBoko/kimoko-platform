"""Event handlers of module `ingestion` (ARCH-02), loaded by every worker through `blueprint`.

`ingestion.verify_upload` (queue `ingest`, i.e. `worker-ingest`) checks a finished upload and
re-writes it encrypted (E3.3c; `services.verification`).
"""

from __future__ import annotations

import procrastinate

from kimoko.core.db import UnitOfWork
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.modules.ingestion.events import UploadCompleted
from kimoko.modules.ingestion.services.verification import UploadVerifier
from kimoko.modules.storage.api import OrganizationKeys, key_provider, object_store

blueprint = procrastinate.Blueprint()


@event_handler(blueprint, UploadCompleted, name="ingestion.verify_upload", queue="ingest")
async def verify_upload(uow: UnitOfWork, received: ReceivedEvent[UploadCompleted]) -> None:
    settings = received.resources.settings
    if settings is None:
        raise RuntimeError("ingestion.verify_upload runs on a worker with storage settings")
    assert received.organization_id is not None  # an upload belongs to an organisation
    verifier = UploadVerifier(object_store(settings), OrganizationKeys(key_provider(settings)))
    await verifier.verify(uow, received.organization_id, received.event.upload_id)
