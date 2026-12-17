"""Tasks of module `ingestion` (ARCHITECTURE.md §10.3), loaded by every worker through
`blueprint` (`kimoko.worker.module_blueprints`).

`storage.working_purge` lives here: it needs to ask `documents` what is still in use and
`identity` which organisations exist, both out of reach of `storage`."""

from __future__ import annotations

import procrastinate
import structlog

from kimoko.core.jobs import resources
from kimoko.modules.identity.api import OrganizationDirectory
from kimoko.modules.ingestion.services.upload_cleanup import UploadCleanup
from kimoko.modules.ingestion.services.working_files import WorkingFileUse
from kimoko.modules.storage.api import WorkingPurge, object_store

blueprint = procrastinate.Blueprint()
_log = structlog.get_logger(__name__)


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


# Daily, 04:30 UTC (DEPLOYMENT.md §19). Off unless `WORKING_PURGE_ENABLED` (ADR 0038).
@blueprint.periodic(cron="30 4 * * *")
@blueprint.task(
    name="storage.working_purge", queue="fixity", pass_context=True, lock="storage.working_purge"
)
async def working_purge(context: procrastinate.JobContext, timestamp: int) -> None:
    job_resources = resources(context)
    settings = job_resources.settings
    if settings is None:
        raise RuntimeError("storage.working_purge runs on a worker with storage settings")
    if not settings.working_purge_enabled:
        _log.info("working_purge_disabled")
        return
    organizations = await OrganizationDirectory(job_resources.sessions).all()
    await WorkingPurge(job_resources.sessions, object_store(settings), WorkingFileUse()).run(
        [o.id for o in organizations]
    )
