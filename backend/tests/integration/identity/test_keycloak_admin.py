"""The Keycloak administration client against the real realm (E1.5c, SECURITY_MODEL §4.4).

Checks what a scripted transport cannot: the service account `kimoko-admin` has exactly enough
rights (create an account, read it, change the `mfa-required` group) and the realm answers as
the client expects.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.identity.api import KeycloakAdminClient
from tests.fixtures.keycloak import KimokoKeycloak

pytestmark = pytest.mark.docker


@pytest.fixture
async def client(kimoko_keycloak: KimokoKeycloak) -> AsyncIterator[KeycloakAdminClient]:
    async with httpx.AsyncClient() as http:
        yield KeycloakAdminClient(kimoko_keycloak.admin_settings, http)


async def _groups(client: KeycloakAdminClient, subject: str) -> set[str]:
    response = await client._request("GET", f"/users/{subject}/groups")
    assert response.status_code == 200
    return {group["name"] for group in response.json()}


async def test_account_lifecycle(client: KeycloakAdminClient):
    email = "Invitee.E15c@example.org"
    assert await client.find_account(email) is None

    created = await client.create_account(email)
    assert await client.create_account(email) == created  # idempotent
    found = await client.find_account(email.lower())
    assert found is not None
    assert found.subject == created.subject

    response = await client._request("GET", f"/users/{created.subject}")
    user = response.json()
    assert user["emailVerified"] is False
    assert set(user["requiredActions"]) == {"VERIFY_EMAIL", "UPDATE_PASSWORD"}
    assert await _groups(client, created.subject) == set()


async def test_second_factor_group(client: KeycloakAdminClient):
    account = await client.create_account("sensitive.e15c@example.org")
    await client.require_second_factor(account.subject, required=True)
    await client.require_second_factor(account.subject, required=True)
    assert await _groups(client, account.subject) == {"mfa-required"}
    await client.require_second_factor(account.subject, required=False)
    await client.require_second_factor(account.subject, required=False)
    assert await _groups(client, account.subject) == set()


async def test_setup_email_without_mail_server_is_unavailable(client: KeycloakAdminClient):
    # The realm has no SMTP server outside a configured stack: the failure is a clean 503.
    account = await client.create_account("nomail.e15c@example.org")
    with pytest.raises(KimokoError) as error:
        await client.send_setup_email(account.subject)
    assert error.value.code is ErrorCode.SERVICE_UNAVAILABLE


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("PUT", "", {"enabled": True}),
        ("POST", "/clients", {"clientId": "e15c-forbidden"}),
        ("POST", "/roles", {"name": "e15c-forbidden"}),
        ("GET", "/authentication/flows", None),
    ],
)
async def test_the_service_account_cannot_administer_the_realm(
    client: KeycloakAdminClient, method: str, path: str, body: object
):
    # Least privilege (SECURITY_MODEL §3): users only, never the realm, clients, roles or flows.
    response = await client._request(method, path, json=body)
    assert response.status_code == 403


async def test_the_service_account_sees_no_client(client: KeycloakAdminClient):
    # Keycloak filters the list instead of refusing it: nothing is visible.
    response = await client._request("GET", "/clients")
    assert response.json() == []
