"""Tasks of module `admin` (ARCHITECTURE.md §10.3, DEPLOYMENT.md §19), loaded by every worker
through `blueprint` (`kimoko.worker.module_blueprints`).

`audit.verify_chain` keeps the name of the pack (ARCHITECTURE.md §10.3, DEPLOYMENT.md §19,
SECURITY_MODEL.md §11) rather than `admin.<verb>_<object>`: the journal belongs to `core.audit`,
`admin` only runs and reports its verification.

`storage.orphan_sweep` lives here too: it iterates over the organisations, which `storage` cannot
list (`identity` is its sibling in the layers). So does `storage.fixity_sweep` (E13.2a, ADR 0092),
which also needs `archiving` to read the pages with their keys.
"""

from __future__ import annotations

from collections.abc import Collection

import procrastinate
import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.config import ConfigurationError, WorkerSettings
from kimoko.core.jobs import resources
from kimoko.modules.admin.services.audit_verification import AuditVerificationService
from kimoko.modules.archiving.api import ArchiveFixitySweep, SealVerification
from kimoko.modules.identity.api import OrganizationDirectory
from kimoko.modules.storage.api import (
    PRIMARY,
    REPLICA,
    OrphanSweep,
    archive_sweeper,
    key_provider,
    object_store,
    replica_store,
)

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


def fixity_sweeps(
    sessions: async_sessionmaker[AsyncSession],
    settings: WorkerSettings,
    copies: Collection[str] | None = None,
) -> list[ArchiveFixitySweep]:
    """One sweep per copy: the primary with `svc-private`, the replica (if configured) with
    `svc-fixity-reader`, read only. `copies` asks for some of them; a copy asked for but not
    configured is a configuration error."""
    provider = key_provider(settings)
    stores = {PRIMARY: object_store(settings)}
    replica = replica_store(settings)
    if replica is not None:
        stores[REPLICA] = replica
    wanted = list(stores) if copies is None else list(copies)
    unknown = [copy for copy in wanted if copy not in stores]
    if unknown:
        raise ConfigurationError(f"copies not configured: {', '.join(unknown)}")
    return [
        ArchiveFixitySweep(sessions, SealVerification(stores[c], provider, copy_location=c))
        for c in wanted
    ]


# Daily, 03:00 UTC, between the journal (02:00) and the orphans (04:00) (DEPLOYMENT.md §19).
# On unless `FIXITY_SWEEP_ENABLED=false` (ADR 0092).
@blueprint.periodic(cron="0 3 * * *")
@blueprint.task(
    name="storage.fixity_sweep", queue="fixity", pass_context=True, lock="storage.fixity_sweep"
)
async def fixity_sweep(context: procrastinate.JobContext, timestamp: int) -> None:
    job_resources = resources(context)
    settings = job_resources.settings
    if settings is None:
        raise RuntimeError("storage.fixity_sweep runs on a worker with storage settings")
    if not settings.fixity_sweep_enabled:
        _log.info("fixity_sweep_disabled")
        return
    sweeps = fixity_sweeps(job_resources.sessions, settings)
    for organization in await OrganizationDirectory(job_resources.sessions).all():
        for sweep in sweeps:
            await sweep.run(organization.id)
