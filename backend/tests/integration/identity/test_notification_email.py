"""E-mail copy of a notification (E2.6b; DEP-06, H-31, ADR 0020; INV-4, SEC-06).

`Notifier.notify` writes `NotificationCreated` with the notification; the handler
`identity.on_notification_created` is run here as `worker-default` would
(`core.handlers.run_handler`), with a mailer that records instead of sending. The SMTP path itself
is covered by `tests/unit/core/test_mail.py` and, on the stack, by RCT-E2-06 (Mailpit).
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.handlers import run_handler
from kimoko.core.jobs import JobResources
from kimoko.core.mail import MailMessage
from kimoko.core.notifications import (
    NotificationCreated,
    NotificationKind,
    Notifier,
    forget_notification_kind,
    notification_kind,
)
from kimoko.modules.identity.handlers import on_notification_created
from kimoko.modules.identity.services.notification_email import UnknownNotificationKindError
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity import test_members_api
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _grant, _user_id

pytestmark = pytest.mark.docker

client = test_members_api.client

HANDLER = "identity.on_notification_created"
APP_URL = "https://app.kimoko.test/"
PRODUCER = AuditActor.system_actor("system:test-producer")
OBJECT = UUID("0193a1b2-0000-7000-8000-0000000026b1")
# Canary (CLAUDE.md §11): a parameter that must never leave the database by e-mail.
CANARY = "canari-e26b-courriel"


class RecordingMailer:
    def __init__(self) -> None:
        self.sent: list[MailMessage] = []

    async def send(self, message: MailMessage) -> None:
        self.sent.append(message)


@pytest.fixture
def mailed() -> Iterator[NotificationKind]:
    declared = notification_kind("test_import_ready", email=True)
    yield declared
    forget_notification_kind(declared.code)


@pytest.fixture
def quiet() -> Iterator[NotificationKind]:
    declared = notification_kind("test_in_app_only")
    yield declared
    forget_notification_kind(declared.code)


@pytest.fixture
async def people(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
) -> dict[str, UUID]:
    pg = kimoko_postgres_at_head
    users = {s: await _user_id(sessions, s) for s in ("sub-ada", "sub-ben")}
    await _grant(pg, ORG_B, users["sub-ada"], "author")
    await _grant(pg, ORG_B, users["sub-ben"], "author")
    await _grant(pg, ORG_C, users["sub-ben"], "author")
    return users


async def _notify(
    sessions: async_sessionmaker[AsyncSession],
    org: UUID,
    recipient: UUID,
    kind: NotificationKind,
    **params: str,
) -> UUID:
    async with UnitOfWork(sessions, DbScope.for_organization(org)) as uow:
        return await Notifier().notify(
            uow,
            PRODUCER,
            recipient=recipient,
            kind=kind,
            object_type="document",
            object_id=OBJECT,
            params=params,
        )


async def _event(pg: KimokoPostgres, notification: UUID) -> tuple[str, UUID]:
    conn = await owner_connection(pg)
    try:
        row = await conn.fetchrow(
            "SELECT id, organization_id, actor_system, aggregate_type FROM app.outbox_event"
            " WHERE event_type = 'NotificationCreated' AND aggregate_id = $1",
            notification,
        )
    finally:
        await conn.close()
    assert row is not None
    assert (row["actor_system"], row["aggregate_type"]) == ("system:test-producer", "notification")
    return str(row["id"]), row["organization_id"]


async def _handle(
    pg: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    notification: UUID,
    mailer: RecordingMailer,
) -> bool:
    event_id, organization_id = await _event(pg, notification)
    return await run_handler(
        sessions,
        handler=HANDLER,
        event=NotificationCreated,
        body=on_notification_created,
        event_id=event_id,
        event_type=NotificationCreated.event_type,
        organization_id=str(organization_id),
        resources=JobResources(sessions, mailer=mailer, app_url=APP_URL),
    )


async def _owner_sql(pg: KimokoPostgres, sql: str, *args: object) -> None:
    conn = await owner_connection(pg)
    try:
        await conn.execute(sql, *args)
    finally:
        await conn.close()


async def _set_email(pg: KimokoPostgres, org: UUID, kind: NotificationKind, value: object) -> None:
    await _owner_sql(
        pg,
        "UPDATE app.organization SET settings = settings || $2::jsonb WHERE id = $1",
        org,
        json.dumps({kind.email_setting: value}),
    )


async def test_a_mailed_kind_sends_one_email_without_content(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    mailed: NotificationKind,
):
    pg = kimoko_postgres_at_head
    mailer = RecordingMailer()
    notification = await _notify(sessions, ORG_B, people["sub-ben"], mailed, ref=CANARY)

    assert await _handle(pg, sessions, notification, mailer) is True
    assert await _handle(pg, sessions, notification, mailer) is False  # replayed: once (ARCH-04)

    [message] = mailer.sent
    assert message.to == "sub-ben@example.org"
    assert message.locale == "fr"
    assert message.subject == "Kimoko : Vous avez une nouvelle notification"
    assert f"https://app.kimoko.test/notifications/{notification}" in message.body
    for text in (message.subject, message.body):
        assert CANARY not in text
        assert str(OBJECT) not in text


async def test_the_email_is_in_the_language_of_the_member(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    mailed: NotificationKind,
):
    pg = kimoko_postgres_at_head
    await _owner_sql(pg, "UPDATE app.app_user SET locale = 'en' WHERE id = $1", people["sub-ben"])
    mailer = RecordingMailer()
    await _handle(pg, sessions, await _notify(sessions, ORG_B, people["sub-ben"], mailed), mailer)
    [message] = mailer.sent
    assert (message.locale, message.subject) == ("en", "Kimoko: You have a new notification")


async def test_the_organisation_setting_overrides_the_catalogue(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    mailed: NotificationKind,
    quiet: NotificationKind,
):
    pg = kimoko_postgres_at_head
    ben = people["sub-ben"]
    mailer = RecordingMailer()
    # Default of the catalogue: in the application only.
    await _handle(pg, sessions, await _notify(sessions, ORG_B, ben, quiet), mailer)
    assert mailer.sent == []
    # H-31: B turns the e-mail off for one kind and on for the other; C keeps the defaults.
    await _set_email(pg, ORG_B, mailed, False)
    await _set_email(pg, ORG_B, quiet, True)
    await _handle(pg, sessions, await _notify(sessions, ORG_B, ben, mailed), mailer)
    assert mailer.sent == []
    await _handle(pg, sessions, await _notify(sessions, ORG_B, ben, quiet), mailer)
    await _handle(pg, sessions, await _notify(sessions, ORG_C, ben, mailed), mailer)
    assert len(mailer.sent) == 2
    # A value that is not a boolean is ignored: the default applies.
    await _set_email(pg, ORG_B, mailed, "no")
    await _handle(pg, sessions, await _notify(sessions, ORG_B, ben, mailed), mailer)
    assert len(mailer.sent) == 3


async def test_no_email_to_a_former_member_or_a_disabled_account(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    mailed: NotificationKind,
):
    pg = kimoko_postgres_at_head
    mailer = RecordingMailer()
    for_ada = await _notify(sessions, ORG_B, people["sub-ada"], mailed)
    for_ben = await _notify(sessions, ORG_B, people["sub-ben"], mailed)
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():  # membership is under FORCE RLS, even for its owner
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            revoked = await conn.execute(
                "UPDATE app.membership SET revoked_at = now()"
                " WHERE organization_id = $1 AND user_id = $2",
                ORG_B,
                people["sub-ada"],
            )
        assert revoked == "UPDATE 1"
    finally:
        await conn.close()
    await _owner_sql(
        pg, "UPDATE app.app_user SET disabled_at = now() WHERE id = $1", people["sub-ben"]
    )
    await _handle(pg, sessions, for_ada, mailer)
    await _handle(pg, sessions, for_ben, mailer)
    assert mailer.sent == []


async def test_an_unknown_kind_fails_the_job_visibly(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    declared = notification_kind("test_declared_elsewhere", email=True)
    try:
        notification = await _notify(sessions, ORG_B, people["sub-ben"], declared)
    finally:
        forget_notification_kind(declared.code)  # as in a worker that never imported it
    mailer = RecordingMailer()
    with pytest.raises(UnknownNotificationKindError):
        await _handle(pg, sessions, notification, mailer)
    assert mailer.sent == []
    # The claim rolled back with the failure: the retried job handles it once declared.
    again = notification_kind("test_declared_elsewhere", email=True)
    try:
        assert await _handle(pg, sessions, notification, mailer) is True
    finally:
        forget_notification_kind(again.code)
    assert len(mailer.sent) == 1


async def test_the_handler_needs_the_mailer_of_worker_default(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    mailed: NotificationKind,
):
    pg = kimoko_postgres_at_head
    notification = await _notify(sessions, ORG_B, people["sub-ben"], mailed)
    event_id, organization_id = await _event(pg, notification)
    with pytest.raises(RuntimeError, match="worker-default only"):
        await run_handler(
            sessions,
            handler=HANDLER,
            event=NotificationCreated,
            body=on_notification_created,
            event_id=event_id,
            event_type=NotificationCreated.event_type,
            organization_id=str(organization_id),
        )
