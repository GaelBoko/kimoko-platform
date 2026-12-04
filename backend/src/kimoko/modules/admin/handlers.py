"""Event handlers of module `admin` (ARCH-02), loaded by every worker through `blueprint`.

`admin.on_audit_verification_requested` completes an `on_demand` report (E2.2b) in the
transaction of its claim (`core.handlers`): the report, its `AUDIT_CHAIN_VERIFIED` entry and the
claim commit together, so a worker killed or a job replayed verifies and journals once.
"""

from __future__ import annotations

import procrastinate

from kimoko.core.db import UnitOfWork
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.modules.admin.events import AuditVerificationRequested
from kimoko.modules.admin.services.audit_verification import complete_report

blueprint = procrastinate.Blueprint()


@event_handler(
    blueprint,
    AuditVerificationRequested,
    name="admin.on_audit_verification_requested",
    queue="default",
)
async def on_audit_verification_requested(
    uow: UnitOfWork, received: ReceivedEvent[AuditVerificationRequested]
) -> None:
    await complete_report(uow, received.event.verification_id, received.organization_id)
