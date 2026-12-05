"""E-mail telling an active account that an invitation waits (E2.6c; H-28, ADR 0016; DEP-06).

Keycloak writes only to an account that has not finished its setup (activation e-mail, E1.5e).
An account already active receives this short message instead, sent by the handler
`identity.on_active_account_invited` (`worker-default`) in the transaction of its claim:

- only for an invitation still pending and unexpired when the job runs (accepted, purged or
  expired: nothing);
- in the language of the account if it has already signed in to Kimoko, French otherwise; never
  to a disabled account;
- with the organisation's name, the expiry date and a link to the application, where the
  invitation is accepted explicitly (`GET /me`, `POST /me/invitations/{id}:accept`). No roles,
  no inviter, no link that acts by itself.

As for notifications (`notification_email`), the message is handed to the relay last: delivery
is at least once. The address is never logged (SEC-06).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

import structlog

from kimoko.core import clock, i18n
from kimoko.core.db import UnitOfWork
from kimoko.core.mail import Mailer, MailMessage
from kimoko.modules.identity.repositories import invitations, users

_log = structlog.get_logger("kimoko.identity")


class InvitationEmailOutcome(StrEnum):
    SENT = "sent"
    NOT_PENDING = "not_pending"
    DISABLED_ACCOUNT = "disabled_account"


def compose_invitation(
    *, to: str, locale: str, organization: str, expires_at: datetime, link: str
) -> MailMessage:
    locale = locale if locale in i18n.SUPPORTED_LOCALES else i18n.DEFAULT_LOCALE
    app = i18n.translate("app.name", locale)
    values = {
        "app": app,
        "organization": organization,
        "expires": expires_at.date().isoformat(),
        "link": link,
    }
    return MailMessage(
        to=to,
        subject=i18n.translate("invitations.email.subject", locale, **values),
        body=i18n.translate("invitations.email.body", locale, **values),
        locale=locale,
    )


async def send_invitation_email(
    uow: UnitOfWork,
    organization_id: UUID,
    invitation_id: UUID,
    *,
    mailer: Mailer,
    app_url: str,
) -> InvitationEmailOutcome:
    session = uow.session
    found = await invitations.for_email(session, invitation_id, organization_id, clock.now())
    outcome = InvitationEmailOutcome.NOT_PENDING
    if found is not None:
        account = await users.find_by_subject(session, found.subject)
        if account is not None and account.disabled_at is not None:
            outcome = InvitationEmailOutcome.DISABLED_ACCOUNT
        else:
            await mailer.send(
                compose_invitation(
                    to=found.email,
                    locale=i18n.DEFAULT_LOCALE if account is None else account.locale,
                    organization=found.organization_name,
                    expires_at=found.expires_at,
                    link=f"{app_url.rstrip('/')}/",
                )
            )
            outcome = InvitationEmailOutcome.SENT
    _log.info(
        "invitation_email",
        organization_id=str(organization_id),
        invitation_id=str(invitation_id),
        outcome=outcome.value,
    )
    return outcome
