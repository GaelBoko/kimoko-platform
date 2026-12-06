"""Tasks of module `ingestion` (ARCHITECTURE.md §10.3), loaded by every worker through
`blueprint` (`kimoko.worker.module_blueprints`)."""

from __future__ import annotations

import procrastinate

from kimoko.core.jobs import resources
from kimoko.modules.ingestion.services.upload_cleanup import UploadCleanup
from kimoko.modules.storage.api import object_store

blueprint = procrastinate.Blueprint()


# Hourly: cancels the multipart uploads abandoned after 24 h (H-24).
@blueprint.periodic(cron="20 * * * *")
@blueprint.task(
    name="ingestion.cleanup_uploads",
    queue="ingest",
    pass_context=True,
    lock="ingestion.cleanup_uploads",
)
async def cleanup_uploads(context: procrastinate.JobContext, timestamp: int) -> None:
    job_resources = resources(context)
    if job_resources.settings is None:
        raise RuntimeError("ingestion.cleanup_uploads runs on a worker with storage settings")
    await UploadCleanup(job_resources.sessions, object_store(job_resources.settings)).run()
