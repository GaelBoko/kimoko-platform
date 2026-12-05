"""E-mail to an active account invited to an organisation (E2.6c; H-28, DEP-06, SEC-06).

`POST /organizations/{id}/invitations` writes `ActiveAccountInvited` with the invitation when the
account has finished its setup (Keycloak writes only to the others); the handler
`identity.on_active_account_invited` is run here as `worker-default` would, with a mailer that
records instead of sending.
"""

from __future__ import annotations

from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.handlers import run_handler
from kimoko.core.jobs import JobResources
from kimoko.modules.identity.events import ActiveAccountInvited
from kimoko.modules.identity.handlers import on_active_account_invited
from tests.fixtures.identity import owner_connection
from tests.fixtures.keycloak import InMemoryIdentityProvider
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity import test_invitations_api
from tests.integration.identity.test_invitations_api import _accept, _account, _invite, _me
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.identity.test_notification_email import RecordingMailer

pytestmark = pytest.mark.docker

client = test_invitations_api.client
admins = test_invitations_api.admins

HANDLER = "identity.on_active_account_invited"
APP_URL = "https://app.kimoko.test"


async def _events(pg: KimokoPostgres, invitation: str) -> list[str]:
    conn = await owner_connection(pg)
    try:
        rows = await conn.fetch(
            "SELECT id FROM app.outbox_event WHERE event_type = 'ActiveAccountInvited'"
            " AND aggregate_id = $1 ORDER BY occurred_at",
            UUID(invitation),
        )
    finally:
        await conn.close()
    return [str(row["id"]) for row in rows]


async def _handle(
    sessions: async_sessionmaker[AsyncSession], event_id: str, mailer: RecordingMailer
) -> bool:
    return await run_handler(
        sessions,
        handler=HANDLER,
        event=ActiveAccountInvited,
        body=on_active_account_invited,
        event_id=event_id,
        event_type=ActiveAccountInvited.event_type,
        organization_id=str(ORG_B),
        resources=JobResources(sessions, mailer=mailer, app_url=APP_URL),
    )


async def test_an_active_account_is_told_once_by_email(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
):
    _account(identity_provider, "sub-dan", needs_setup=False)
    response = await _invite(client, "sub-dan@example.org", ["archivist"])
    assert response.status_code == 201
    invitation = response.json()["id"]
    [event_id] = await _events(kimoko_postgres_at_head, invitation)

    mailer = RecordingMailer()
    assert await _handle(sessions, event_id, mailer) is True
    assert await _handle(sessions, event_id, mailer) is False  # replayed: once (ARCH-04)
    [message] = mailer.sent
    assert message.to == "sub-dan@example.org"
    assert message.locale == "fr"  # never signed in to Kimoko: French
    assert message.subject == "Kimoko : une invitation à rejoindre « Organisation org-b »"
    assert "https://app.kimoko.test/" in message.body
    assert response.json()["expires_at"][:10] in message.body
    # No role, no identifier, no action link (acceptance is explicit in the application).
    for text in (message.subject, message.body):
        assert "archivist" not in text
        assert invitation not in text
    assert identity_provider.setup_emails == []


async def test_an_account_still_to_set_up_gets_the_keycloak_email_only(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
    kimoko_postgres_at_head: KimokoPostgres,
):
    response = await _invite(client, "zoe.nouvelle@example.org", ["author"])
    assert response.status_code == 201
    assert await _events(kimoko_postgres_at_head, response.json()["id"]) == []
    assert len(identity_provider.setup_emails) == 1


async def test_no_email_once_accepted_or_for_a_disabled_account(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
):
    pg = kimoko_postgres_at_head
    _account(identity_provider, "sub-dan", needs_setup=False)
    _account(identity_provider, "sub-eve", needs_setup=False)
    for_dan = (await _invite(client, "sub-dan@example.org", ["author"])).json()["id"]
    for_eve = (await _invite(client, "sub-eve@example.org", ["author"])).json()["id"]
    # Dan accepts before the worker runs; Eve's account (known to Kimoko) is disabled.
    assert (await _accept(client, "sub-dan", for_dan)).status_code == 200
    await _me(client, "sub-eve")  # first sign-in: Kimoko knows the account
    conn = await owner_connection(pg)
    try:
        await conn.execute(
            "UPDATE app.app_user SET disabled_at = now() WHERE keycloak_sub = 'sub-eve'"
        )
    finally:
        await conn.close()

    mailer = RecordingMailer()
    for invitation in (for_dan, for_eve):
        [event_id] = await _events(pg, invitation)
        assert await _handle(sessions, event_id, mailer) is True
    assert mailer.sent == []


async def test_the_email_is_in_the_language_of_a_known_account(
    client: httpx.AsyncClient,
    admins: dict[str, UUID],
    identity_provider: InMemoryIdentityProvider,
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
):
    pg = kimoko_postgres_at_head
    _account(identity_provider, "sub-eve", needs_setup=False)
    await _me(client, "sub-eve")  # first sign-in: Kimoko knows the account
    conn = await owner_connection(pg)
    try:
        await conn.execute("UPDATE app.app_user SET locale = 'en' WHERE keycloak_sub = 'sub-eve'")
    finally:
        await conn.close()
    invitation = (await _invite(client, "sub-eve@example.org", ["author"])).json()["id"]
    [event_id] = await _events(pg, invitation)
    mailer = RecordingMailer()
    await _handle(sessions, event_id, mailer)
    [message] = mailer.sent
    assert message.subject == "Kimoko: an invitation to join “Organisation org-b”"
