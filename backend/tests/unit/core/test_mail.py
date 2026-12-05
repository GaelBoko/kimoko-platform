"""`core.mail` and the e-mail rules of `core.notifications` without a relay (E2.6b; H-31)."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import ClassVar
from uuid import UUID

import pytest
from pydantic import SecretStr

from kimoko import worker
from kimoko.core import events, mail
from kimoko.core.config import PublisherSettings, WorkerSettings
from kimoko.core.mail import MailMessage, SmtpMailer
from kimoko.core.notifications import NotificationCreated, NotificationKind, email_enabled
from kimoko.modules.identity.services.notification_email import compose, notification_link

MESSAGE = MailMessage(to="ben@example.org", subject="Sujet", body="Corps", locale="fr")


def _mailer(user: str | None = "kimoko") -> SmtpMailer:
    return SmtpMailer(
        host="smtp-relay",
        port=1025,
        user=user,
        password=SecretStr("not-a-real-password"),
        sender="Kimoko <no-reply@kimoko.test>",
    )


class _FakeSmtp:
    """Stands for `smtplib.SMTP`: records the conversation."""

    extensions: ClassVar[frozenset[str]] = frozenset()
    log: ClassVar[list[tuple[str, object]]] = []

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.log.append(("connect", (host, port, timeout)))

    def __enter__(self) -> _FakeSmtp:
        return self

    def __exit__(self, *exc: object) -> None:
        self.log.append(("quit", None))

    def ehlo(self) -> None:
        self.log.append(("ehlo", None))

    def has_extn(self, name: str) -> bool:
        return name in self.extensions

    def starttls(self, context: object) -> None:
        self.log.append(("starttls", None))

    def login(self, user: str, password: str) -> None:
        self.log.append(("login", (user, password)))

    def send_message(self, message: EmailMessage) -> None:
        self.log.append(("send", message))


@pytest.fixture
def smtp(monkeypatch: pytest.MonkeyPatch) -> type[_FakeSmtp]:
    _FakeSmtp.log = []
    _FakeSmtp.extensions = frozenset()
    monkeypatch.setattr(smtplib, "SMTP", _FakeSmtp)
    return _FakeSmtp


def test_a_message_is_plain_text_and_marked_automatic():
    composed = _mailer().compose(MESSAGE)
    assert composed["From"] == "Kimoko <no-reply@kimoko.test>"
    assert composed["To"] == "ben@example.org"
    assert composed["Subject"] == "Sujet"
    assert composed["Auto-Submitted"] == "auto-generated"
    assert composed["Content-Language"] == "fr"
    assert composed.get_content_type() == "text/plain"
    assert not composed.is_multipart()  # no attachment


async def test_the_development_relay_gets_the_message_in_clear(smtp: type[_FakeSmtp]):
    await _mailer().send(MESSAGE)
    steps = [step for step, _ in smtp.log]
    assert steps == ["connect", "ehlo", "send", "quit"]
    assert smtp.log[0][1] == ("smtp-relay", 1025, mail.TIMEOUT_SECONDS)


async def test_a_relay_offering_tls_and_auth_gets_both(smtp: type[_FakeSmtp]):
    smtp.extensions = frozenset({"starttls", "auth"})
    await _mailer().send(MESSAGE)
    steps = [step for step, _ in smtp.log]
    assert steps == ["connect", "ehlo", "starttls", "ehlo", "login", "send", "quit"]
    assert ("login", ("kimoko", "not-a-real-password")) in smtp.log


async def test_no_login_without_a_user(smtp: type[_FakeSmtp]):
    smtp.extensions = frozenset({"auth"})
    await _mailer(user=None).send(MESSAGE)
    assert "login" not in [step for step, _ in smtp.log]


def test_the_email_setting_of_the_organisation_overrides_the_catalogue():
    mailed, quiet = NotificationKind("import_ready", email=True), NotificationKind("x_seen")
    assert mailed.email_setting == "notifications.email.import_ready"
    assert email_enabled(mailed, {}) is True
    assert email_enabled(quiet, {}) is False
    assert email_enabled(mailed, {"notifications.email.import_ready": False}) is False
    assert email_enabled(quiet, {"notifications.email.x_seen": True}) is True
    # Not a boolean: ignored (H-31), never read as true.
    assert email_enabled(quiet, {"notifications.email.x_seen": "yes"}) is False
    assert email_enabled(quiet, {"notifications.email.x_seen": 1}) is False


def test_notification_created_carries_the_identifier_only():
    event = NotificationCreated(notification_id=UUID(int=1))
    assert events.event_class("NotificationCreated") is NotificationCreated
    assert event.payload() == {"notification_id": str(UUID(int=1))}
    assert (event.aggregate_type, event.aggregate_id) == ("notification", UUID(int=1))


def test_the_email_has_a_title_and_a_link_in_the_language_of_the_reader():
    link = notification_link("https://app.kimoko.test/", UUID(int=2))
    assert link == f"https://app.kimoko.test/notifications/{UUID(int=2)}"
    french = compose(to="a@example.org", locale="fr", kind="unknown_kind", link=link)
    assert french.subject == "Kimoko : Vous avez une nouvelle notification"
    assert link in french.body
    english = compose(to="a@example.org", locale="en", kind="unknown_kind", link=link)
    assert english.subject == "Kimoko: You have a new notification"
    # An unsupported language falls back to French.
    assert compose(to="a@example.org", locale="ln", kind="k", link=link).locale == "fr"


def _settings(**values: object) -> WorkerSettings:
    return WorkerSettings.model_construct(**values)


def test_only_the_default_queue_gets_the_mailer():
    default = worker.WorkerPlan(
        "worker-default",
        ("default", "outbox"),
        _settings(
            smtp_host="smtp-relay",
            smtp_port=1025,
            smtp_user="kimoko",
            smtp_password_file=SecretStr("x"),
            mail_from="no-reply@kimoko.test",
            kimoko_app_url="https://app.kimoko.test",
        ),
    )
    sessions = object()
    resources = worker.job_resources(default, sessions)  # type: ignore[arg-type]
    assert isinstance(resources.mailer, SmtpMailer)
    assert resources.app_url == "https://app.kimoko.test"
    ingest = worker.WorkerPlan("worker-ingest", ("ingest",), _settings())
    assert worker.job_resources(ingest, sessions).mailer is None  # type: ignore[arg-type]
    publisher = worker.WorkerPlan(
        "worker-publisher", ("publication",), PublisherSettings.model_construct()
    )
    assert worker.job_resources(publisher, sessions).mailer is None  # type: ignore[arg-type]
