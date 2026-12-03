"""Tasks of module `identity` (ARCHITECTURE.md §10.3, DEPLOYMENT.md §19), loaded by every worker
through `blueprint` (`kimoko.worker.module_blueprints`)."""

from __future__ import annotations

import procrastinate

from kimoko.core.jobs import resources
from kimoko.modules.identity.services.invitation_cleanup import InvitationCleanup

blueprint = procrastinate.Blueprint()


# Daily, 01:00 UTC: before the outbox purges (01:30, 01:45) and the journal check (02:00).
@blueprint.periodic(cron="0 1 * * *")
@blueprint.task(
    name="identity.cleanup_invitations",
    queue="default",
    pass_context=True,
    lock="identity.cleanup_invitations",
)
async def cleanup_invitations(context: procrastinate.JobContext, timestamp: int) -> None:
    await InvitationCleanup(resources(context).sessions).run()
