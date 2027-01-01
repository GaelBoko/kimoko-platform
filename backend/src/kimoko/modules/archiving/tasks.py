"""Tasks of module `archiving` (ARCHITECTURE.md §10.3, DEPLOYMENT.md §19), loaded by every worker
through `blueprint` (`kimoko.worker.module_blueprints`)."""

from __future__ import annotations

import procrastinate

from kimoko.core.jobs import resources
from kimoko.modules.archiving.services.export_end import ExportEnd
from kimoko.modules.identity.api import OrganizationDirectory
from kimoko.modules.storage.api import object_store

blueprint = procrastinate.Blueprint()


# Daily, 01:20 UTC, on the queue of `worker-default`, which holds the private store (ADR 0093).
@blueprint.periodic(cron="20 1 * * *")
@blueprint.task(
    name="archiving.expire_exports",
    queue="fixity",
    pass_context=True,
    lock="archiving.expire_exports",
)
async def expire_exports(context: procrastinate.JobContext, timestamp: int) -> None:
    job_resources = resources(context)
    if job_resources.settings is None:
        raise RuntimeError("archiving.expire_exports runs on a worker with storage settings")
    organizations = await OrganizationDirectory(job_resources.sessions).all()
    store = object_store(job_resources.settings)
    await ExportEnd(job_resources.sessions, store).run(o.id for o in organizations)
