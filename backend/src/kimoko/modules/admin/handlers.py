"""Event handlers of module `admin` (ARCH-02), loaded by every worker through `blueprint`.

`admin.on_audit_verification_requested` completes an `on_demand` report (E2.2b) in the
transaction of its claim (`core.handlers`): the report, its `AUDIT_CHAIN_VERIFIED` entry and the
claim commit together, so a worker killed or a job replayed verifies and journals once.

`admin.on_fixity_failed` (E13.2a, ADR 0092) is the alert of a stored object found missing,
unreadable or altered (`FixityFailed`, from `storage`): a notification to each `org_admin` and
`archivist` of the organisation, and one `error` line in the technical log, for the alert rules of
the supervision. Identifiers and the name of the copy only, never content.
"""

from __future__ import annotations

from typing import Final

import procrastinate
import structlog

from kimoko.core.audit import AuditActor
from kimoko.core.db import UnitOfWork
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.core.notifications import Notifier, notification_kind
from kimoko.modules.admin.events import AuditVerificationRequested
from kimoko.modules.admin.services.audit_verification import complete_report
from kimoko.modules.identity.api import members_with_roles
from kimoko.modules.storage.api import FixityFailed

blueprint = procrastinate.Blueprint()
_log = structlog.get_logger(__name__)

# E-mailed by default: an integrity failure cannot wait for the next sign-in (H-31 lets an
# organisation turn the copy off).
FIXITY_FAILED: Final = notification_kind("fixity_failed", email=True)
FIXITY_ALERT_ROLES: Final = frozenset({"org_admin", "archivist"})
_ALERT_ACTOR: Final = AuditActor.system_actor("system:fixity_alert")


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


@event_handler(blueprint, FixityFailed, name="admin.on_fixity_failed", queue="default")
async def on_fixity_failed(uow: UnitOfWork, received: ReceivedEvent[FixityFailed]) -> None:
    organization_id = received.organization_id
    if organization_id is None:  # a stored file always belongs to an organisation
        raise RuntimeError("FixityFailed without an organisation")
    event = received.event
    _log.error(
        "fixity_alert",
        organization_id=str(organization_id),
        file_id=str(event.file_object_id),
        copy_location=event.copy_location,
        event_id=str(received.event_id),
    )
    notifier = Notifier()
    for recipient in sorted(await members_with_roles(uow, organization_id, FIXITY_ALERT_ROLES)):
        await notifier.notify(
            uow,
            _ALERT_ACTOR,
            recipient=recipient,
            kind=FIXITY_FAILED,
            object_type="file_object",
            object_id=event.file_object_id,
            params={"copy_location": event.copy_location},
        )
