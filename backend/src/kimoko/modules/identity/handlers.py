"""Event handlers of module `identity` (ARCH-02), loaded by every worker through `blueprint`.

`identity.on_notification_created` (queue `default`, i.e. `worker-default`, the only worker with
the SMTP relay, DEP-06) sends the e-mail copy of a notification when its kind and the
organisation's settings ask for it (E2.6b, H-31; `services.notification_email`).
`identity.on_active_account_invited` (same queue) tells an active account that an invitation
waits (E2.6c; `services.invitation_email`).
"""

from __future__ import annotations

import procrastinate

from kimoko.core.db import UnitOfWork
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.core.jobs import JobResources
from kimoko.core.mail import Mailer
from kimoko.core.notifications import NotificationCreated
from kimoko.modules.identity.events import ActiveAccountInvited
from kimoko.modules.identity.services.invitation_email import send_invitation_email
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
    mailer, app_url = _mail(received.resources, "identity.on_notification_created")
    assert received.organization_id is not None  # a notification belongs to an organisation
    await send_notification_email(
        uow,
        received.organization_id,
        received.event.notification_id,
        mailer=mailer,
        app_url=app_url,
    )


@event_handler(
    blueprint,
    ActiveAccountInvited,
    name="identity.on_active_account_invited",
    queue="default",
)
async def on_active_account_invited(
    uow: UnitOfWork, received: ReceivedEvent[ActiveAccountInvited]
) -> None:
    mailer, app_url = _mail(received.resources, "identity.on_active_account_invited")
    assert received.organization_id is not None  # an invitation belongs to an organisation
    await send_invitation_email(
        uow,
        received.organization_id,
        received.event.invitation_id,
        mailer=mailer,
        app_url=app_url,
    )


def _mail(resources: JobResources, handler: str) -> tuple[Mailer, str]:
    if resources.mailer is None or resources.app_url is None:
        raise RuntimeError(f"{handler} runs on worker-default only")
    return resources.mailer, resources.app_url
