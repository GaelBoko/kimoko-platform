"""Tasks of module `admin` (ARCHITECTURE.md §10.3, DEPLOYMENT.md §19), loaded by every worker
through `blueprint` (`kimoko.worker.module_blueprints`).

`audit.verify_chain` keeps the name of the pack (ARCHITECTURE.md §10.3, DEPLOYMENT.md §19,
SECURITY_MODEL.md §11) rather than `admin.<verb>_<object>`: the journal belongs to `core.audit`,
`admin` only runs and reports its verification.
"""

from __future__ import annotations

import procrastinate

from kimoko.core.jobs import resources
from kimoko.modules.admin.services.audit_verification import AuditVerificationService

blueprint = procrastinate.Blueprint()


# Daily, 02:00 UTC, after the purges of 01:00-01:45 (DEPLOYMENT.md §19).
@blueprint.periodic(cron="0 2 * * *")
@blueprint.task(
    name="audit.verify_chain", queue="default", pass_context=True, lock="audit.verify_chain"
)
async def verify_chain(context: procrastinate.JobContext, timestamp: int) -> None:
    await AuditVerificationService(resources(context).sessions).run_scheduled()
