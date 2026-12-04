"""Outgoing e-mail through the SMTP relay, the only exit of the private zone (DEP-06; E2.6b).

`Mailer` is what a handler receives (`core.jobs.JobResources.mailer`, `worker-default` only);
`SmtpMailer` sends with `smtplib` from the standard library, in a thread so that the event loop
of the worker never blocks. In development the relay is the local inbox `smtp-relay` (Mailpit,
ADR 0019).

A message holds a subject, a plain-text body and one recipient: no documentary content, no
attachment (SECURITY_MODEL.md §14.1). The recipient's address is personal data: it is never logged.
"""

from __future__ import annotations

import asyncio
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Final, Protocol

from pydantic import SecretStr

TIMEOUT_SECONDS: Final = 30


@dataclass(frozen=True, slots=True)
class MailMessage:
    to: str
    subject: str
    body: str
    locale: str


class Mailer(Protocol):
    async def send(self, message: MailMessage) -> None:
        """Hand the message to the relay; raises on failure (the job retries)."""
        ...


@dataclass(frozen=True, slots=True)
class SmtpMailer:
    host: str
    port: int
    user: str | None
    password: SecretStr | None
    sender: str

    async def send(self, message: MailMessage) -> None:
        await asyncio.to_thread(self._send, self.compose(message))

    def compose(self, message: MailMessage) -> EmailMessage:
        mail = EmailMessage()
        mail["From"] = self.sender
        mail["To"] = message.to
        mail["Subject"] = message.subject
        mail["Auto-Submitted"] = "auto-generated"  # RFC 3834: no automatic replies
        mail.set_content(message.body)
        mail["Content-Language"] = message.locale  # after set_content, which resets Content-*
        return mail

    def _send(self, mail: EmailMessage) -> None:
        with smtplib.SMTP(self.host, self.port, timeout=TIMEOUT_SECONDS) as smtp:
            smtp.ehlo()
            # The relay of an installation may require TLS; the development inbox offers none.
            # Enforcing TLS (no clear-text fallback) is a deployment setting to come (DEP-06).
            if smtp.has_extn("starttls"):
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
            if self.user and self.password is not None and smtp.has_extn("auth"):
                smtp.login(self.user, self.password.get_secret_value())
            smtp.send_message(mail)
