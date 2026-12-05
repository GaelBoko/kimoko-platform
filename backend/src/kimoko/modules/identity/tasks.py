"""Tasks of module `identity` (ARCHITECTURE.md §10.3, DEPLOYMENT.md §19), loaded by every worker
through `blueprint` (`kimoko.worker.module_blueprints`)."""

from __future__ import annotations

import procrastinate

from kimoko.core.jobs import resources
from kimoko.modules.identity.services.invitation_cleanup import InvitationCleanup
from kimoko.modules.identity.services.notifications import NotificationCleanup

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


# Daily, 01:05 UTC: notifications read over 180 days ago (DATABASE_DESIGN.md §13.6, E2.6).
@blueprint.periodic(cron="5 1 * * *")
@blueprint.task(
    name="identity.cleanup_notifications",
    queue="default",
    pass_context=True,
    lock="identity.cleanup_notifications",
)
async def cleanup_notifications(context: procrastinate.JobContext, timestamp: int) -> None:
    await NotificationCleanup(resources(context).sessions).run()
