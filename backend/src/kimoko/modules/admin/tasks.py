"""Tasks of module `admin` (ARCHITECTURE.md §10.3, DEPLOYMENT.md §19), loaded by every worker
through `blueprint` (`kimoko.worker.module_blueprints`).

`audit.verify_chain` keeps the name of the pack (ARCHITECTURE.md §10.3, DEPLOYMENT.md §19,
SECURITY_MODEL.md §11) rather than `admin.<verb>_<object>`: the journal belongs to `core.audit`,
`admin` only runs and reports its verification.

`storage.orphan_sweep` lives here too: it iterates over the organisations, which `storage` cannot
list (`identity` is its sibling in the layers).
"""

from __future__ import annotations

import procrastinate
import structlog

from kimoko.core.jobs import resources
from kimoko.modules.admin.services.audit_verification import AuditVerificationService
from kimoko.modules.identity.api import OrganizationDirectory
from kimoko.modules.storage.api import OrphanSweep, archive_sweeper

blueprint = procrastinate.Blueprint()
_log = structlog.get_logger(__name__)


# Daily, 02:00 UTC, after the purges of 01:00-01:45 (DEPLOYMENT.md §19).
@blueprint.periodic(cron="0 2 * * *")
@blueprint.task(
    name="audit.verify_chain", queue="default", pass_context=True, lock="audit.verify_chain"
)
async def verify_chain(context: procrastinate.JobContext, timestamp: int) -> None:
    await AuditVerificationService(resources(context).sessions).run_scheduled()


# Daily, 04:00 UTC (DEPLOYMENT.md §19). Off unless `ORPHAN_SWEEP_ENABLED` (ADR 0037).
@blueprint.periodic(cron="0 4 * * *")
@blueprint.task(
    name="storage.orphan_sweep", queue="fixity", pass_context=True, lock="storage.orphan_sweep"
)
async def orphan_sweep(context: procrastinate.JobContext, timestamp: int) -> None:
    job_resources = resources(context)
    settings = job_resources.settings
    if settings is None:
        raise RuntimeError("storage.orphan_sweep runs on a worker with storage settings")
    if not settings.orphan_sweep_enabled:
        _log.info("orphan_sweep_disabled")
        return
    organizations = await OrganizationDirectory(job_resources.sessions).all()
    await OrphanSweep(job_resources.sessions, archive_sweeper(settings)).run(
        [o.id for o in organizations]
    )
