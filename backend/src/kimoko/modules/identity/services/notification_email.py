"""E-mail copy of a notification (E2.6b; DEP-06, SECURITY_MODEL.md §14.1; H-31, ADR 0020).

Run by the handler `identity.on_notification_created` (`worker-default`) in the transaction of its
claim (`core.handlers`), in the organisation of the notification and without a user:

1. reads the notification (none: nothing to send);
2. finds its kind in the catalogue of the process (unknown: the job fails, visibly, rather than
   guess) and the organisation's setting `notifications.email.<kind>`, read now (H-31);
3. writes only to an account still enabled and still a member of the organisation;
4. sends the title of the kind (`notifications.<kind>.title`, or a generic one) in the member's
   language, and a link to the application. Never the parameters, the object or any documentary
   content: the screen reads the object with the reader's rights (INV-4, INV-9).

The message is handed to the relay last, just before the commit of the claim. If the commit then
fails, the job runs again and the member may receive the e-mail twice: delivery is *at least
once* (an e-mail cannot be taken back; losing it silently would be worse).
"""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

import structlog

from kimoko.core import i18n
from kimoko.core.db import UnitOfWork
from kimoko.core.mail import Mailer, MailMessage
from kimoko.core.notifications import email_enabled, notification_kinds
from kimoko.modules.identity.repositories import memberships, notifications, organizations, users

_log = structlog.get_logger("kimoko.identity")


class UnknownNotificationKindError(RuntimeError):
    """The kind is not declared in this worker: a defect, the job fails and stays visible."""


class Outcome(StrEnum):
    SENT = "sent"
    NOT_FOUND = "not_found"
    DISABLED = "email_disabled"
    NOT_A_MEMBER = "not_a_member"


def compose(*, to: str, locale: str, kind: str, link: str) -> MailMessage:
    locale = locale if locale in i18n.SUPPORTED_LOCALES else i18n.DEFAULT_LOCALE
    app = i18n.translate("app.name", locale)
    title_key = f"notifications.{kind}.title"
    title = i18n.translate(
        title_key if i18n.has_message(title_key, locale) else "notifications.email.default_title",
        locale,
    )
    return MailMessage(
        to=to,
        subject=i18n.translate("notifications.email.subject", locale, app=app, title=title),
        body=i18n.translate("notifications.email.body", locale, app=app, title=title, link=link),
        locale=locale,
    )


def notification_link(app_url: str, notification_id: UUID) -> str:
    return f"{app_url.rstrip('/')}/notifications/{notification_id}"


async def send_notification_email(
    uow: UnitOfWork,
    organization_id: UUID,
    notification_id: UUID,
    *,
    mailer: Mailer,
    app_url: str,
) -> Outcome:
    session = uow.session
    found = await notifications.delivery(session, organization_id, notification_id)
    outcome = Outcome.NOT_FOUND
    if found is not None:
        kind = notification_kinds().get(found.kind)
        if kind is None:
            raise UnknownNotificationKindError(f"notification kind not declared: {found.kind}")
        organization = await organizations.detail(session, organization_id)
        settings = {} if organization is None else organization.settings
        contact = await users.contact(session, found.recipient)
        if not email_enabled(kind, settings):
            outcome = Outcome.DISABLED
        elif (
            contact is None
            or contact.disabled_at is not None
            or await memberships.active_membership(session, organization_id, found.recipient)
            is None
        ):
            outcome = Outcome.NOT_A_MEMBER
        else:
            link = notification_link(app_url, notification_id)
            await mailer.send(
                compose(to=contact.email, locale=contact.locale, kind=kind.code, link=link)
            )
            outcome = Outcome.SENT
    # Identifiers only: never the address (SEC-06).
    _log.info(
        "notification_email",
        organization_id=str(organization_id),
        notification_id=str(notification_id),
        outcome=outcome.value,
    )
    return outcome
