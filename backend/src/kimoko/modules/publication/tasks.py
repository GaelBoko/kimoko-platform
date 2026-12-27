"""Tasks of module `publication` (ARCHITECTURE.md §10.3, DEPLOYMENT.md §19), loaded by every
worker through `blueprint` (`kimoko.worker.module_blueprints`)."""

from __future__ import annotations

import procrastinate

from kimoko.core.jobs import resources
from kimoko.modules.identity.api import OrganizationDirectory
from kimoko.modules.publication.services.lifecycle import PublicationLifecycleService

blueprint = procrastinate.Blueprint()


# Daily, 00:15 UTC, on the publisher's queue (ARCHITECTURE.md §10.3, DEPLOYMENT.md §19; E12.1a,
# ADR 0083): `public-api` hides an expired publication from the instant of `expires_at` (API-17);
# the task moves it to `expired` and has its public copy deleted (H-23).
@blueprint.periodic(cron="15 0 * * *")
@blueprint.task(
    name="publication.expire_due",
    queue="publication",
    pass_context=True,
    lock="publication.expire_due",
)
async def expire_due(context: procrastinate.JobContext, timestamp: int) -> None:
    sessions = resources(context).sessions
    organizations = await OrganizationDirectory(sessions).all()
    await PublicationLifecycleService(sessions).expire_due(o.id for o in organizations)
