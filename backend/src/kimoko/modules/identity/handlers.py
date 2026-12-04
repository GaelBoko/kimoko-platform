"""Event handlers of module `identity` (ARCH-02), loaded by every worker through `blueprint`.

`identity.on_notification_created` (queue `default`, i.e. `worker-default`, the only worker with
the SMTP relay, DEP-06) sends the e-mail copy of a notification when its kind and the
organisation's settings ask for it (E2.6b, H-31; `services.notification_email`).
"""

from __future__ import annotations

import procrastinate

from kimoko.core.db import UnitOfWork
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.core.notifications import NotificationCreated
from kimoko.modules.identity.services.notification_email import send_notification_email

blueprint = procrastinate.Blueprint()


@event_handler(
    blueprint,
    NotificationCreated,
    name="identity.on_notification_created",
    queue="default",
)
async def on_notification_created(
    uow: UnitOfWork, received: ReceivedEvent[NotificationCreated]
) -> None:
    resources = received.resources
    if resources.mailer is None or resources.app_url is None:
        raise RuntimeError("identity.on_notification_created runs on worker-default only")
    assert received.organization_id is not None  # a notification belongs to an organisation
    await send_notification_email(
        uow,
        received.organization_id,
        received.event.notification_id,
        mailer=resources.mailer,
        app_url=resources.app_url,
    )
