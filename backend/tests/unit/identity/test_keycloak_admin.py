"""Keycloak administration client (E1.5c) against a scripted HTTP transport."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest
from pydantic import SecretStr
from structlog.testing import capture_logs

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.identity.api import KeycloakAdminClient, KeycloakAdminSettings

BASE = "http://keycloak:8080"
ADMIN = f"{BASE}/admin/realms/kimoko"
TOKEN_URL = f"{BASE}/realms/kimoko/protocol/openid-connect/token"
SUBJECT = "6f1c2b0e-0000-4000-8000-000000000001"
GROUP = "9a9a9a9a-0000-4000-8000-000000000009"
EMAIL = "Membre.Fictif@example.org"

Handler = Callable[[httpx.Request], httpx.Response]


class Keycloak:
    """Scripted Keycloak: records every request, answers from `routes`."""

    def __init__(self, routes: dict[tuple[str, str], Handler]) -> None:
        self.routes = routes
        self.requests: list[httpx.Request] = []
        self.tokens_issued = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url).split("?")[0]
        if url == TOKEN_URL:
            self.tokens_issued += 1
            return httpx.Response(
                200, json={"access_token": f"token-{self.tokens_issued}", "expires_in": 300}
            )
        handler = self.routes.get((request.method, url.removeprefix(ADMIN)))
        return handler(request) if handler else httpx.Response(404)

    def admin_requests(self) -> list[httpx.Request]:
        return [r for r in self.requests if str(r.url).startswith(ADMIN)]


def _client(keycloak: Keycloak) -> KeycloakAdminClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(keycloak))
    settings = KeycloakAdminSettings(
        base_url=BASE, realm="kimoko", client_id="kimoko-admin", client_secret=SecretStr("s3cr3t")
    )
    return KeycloakAdminClient(settings, http)


def _users(*emails: str) -> Handler:
    return lambda _: httpx.Response(
        200, json=[{"id": f"id-{i}", "email": e} for i, e in enumerate(emails)]
    )


async def test_find_account_matches_the_exact_email_case_insensitively():
    keycloak = Keycloak({("GET", "/users"): _users("autre@example.org", EMAIL.lower())})
    account = await _client(keycloak).find_account(EMAIL)
    assert account is not None
    assert account.subject == "id-1"
    query = keycloak.admin_requests()[0].url.params
    assert query["email"] == EMAIL
    assert query["exact"] == "true"


async def test_find_account_tells_whether_the_account_still_needs_its_setup():
    users = [
        {"id": "id-new", "email": "new@example.org", "emailVerified": False},
        {"id": "id-old", "email": "old@example.org", "emailVerified": True},
        {"id": "id-odd", "email": "odd@example.org"},
    ]
    keycloak = Keycloak({("GET", "/users"): lambda _: httpx.Response(200, json=users)})
    client = _client(keycloak)
    assert [
        (await client.find_account(email)).needs_setup  # type: ignore[union-attr]
        for email in ("new@example.org", "old@example.org", "odd@example.org")
    ] == [True, False, True]


async def test_find_account_returns_none_when_absent():
    keycloak = Keycloak({("GET", "/users"): _users()})
    assert await _client(keycloak).find_account(EMAIL) is None


async def test_create_account_with_setup_actions_and_no_role():
    created = httpx.Response(201, headers={"Location": f"{ADMIN}/users/{SUBJECT}"})
    keycloak = Keycloak({("POST", "/users"): lambda _: created})
    account = await _client(keycloak).create_account(EMAIL)
    assert account.subject == SUBJECT
    assert account.needs_setup
    body = json.loads(keycloak.admin_requests()[0].content)
    assert body == {
        "username": EMAIL,
        "email": EMAIL,
        "enabled": True,
        "emailVerified": False,
        "requiredActions": ["VERIFY_EMAIL", "UPDATE_PASSWORD"],
    }
    # Roles live in the application, never in Keycloak (CLAUDE.md §10.1).
    assert "realmRoles" not in body
    assert "groups" not in body


async def test_create_account_is_idempotent_on_conflict():
    keycloak = Keycloak(
        {("POST", "/users"): lambda _: httpx.Response(409), ("GET", "/users"): _users(EMAIL)}
    )
    account = await _client(keycloak).create_account(EMAIL)
    assert account.subject == "id-0"


async def test_send_setup_email_asks_for_address_check_and_password():
    keycloak = Keycloak(
        {("PUT", f"/users/{SUBJECT}/execute-actions-email"): lambda _: httpx.Response(204)}
    )
    await _client(keycloak).send_setup_email(SUBJECT)
    request = keycloak.admin_requests()[0]
    assert json.loads(request.content) == ["VERIFY_EMAIL", "UPDATE_PASSWORD"]
    assert request.url.params["lifespan"] == str(3 * 24 * 3600)


@pytest.mark.parametrize(("required", "method"), [(True, "PUT"), (False, "DELETE")])
async def test_second_factor_group_membership(required: bool, method: str):
    keycloak = Keycloak(
        {
            ("GET", "/groups"): lambda _: httpx.Response(
                200,
                json=[
                    {"id": "other", "name": "mfa-required-old"},
                    {"id": GROUP, "name": "mfa-required"},
                ],
            ),
            (method, f"/users/{SUBJECT}/groups/{GROUP}"): lambda _: httpx.Response(204),
        }
    )
    client = _client(keycloak)
    await client.require_second_factor(SUBJECT, required=required)
    await client.require_second_factor(SUBJECT, required=required)
    calls = [
        (r.method, str(r.url).split("?")[0].removeprefix(ADMIN)) for r in keycloak.admin_requests()
    ]
    # The group is resolved once, by its exact name.
    assert calls == [
        ("GET", "/groups"),
        (method, f"/users/{SUBJECT}/groups/{GROUP}"),
        (method, f"/users/{SUBJECT}/groups/{GROUP}"),
    ]


async def test_access_token_is_cached_and_renewed_once_on_401():
    answers = iter(
        [httpx.Response(401), httpx.Response(200, json=[]), httpx.Response(200, json=[])]
    )
    keycloak = Keycloak({("GET", "/users"): lambda _: next(answers)})
    client = _client(keycloak)
    assert await client.find_account(EMAIL) is None
    assert await client.find_account(EMAIL) is None
    assert keycloak.tokens_issued == 2
    bearer = [r.headers["Authorization"] for r in keycloak.admin_requests()]
    assert bearer == ["Bearer token-1", "Bearer token-2", "Bearer token-2"]
    token_request = next(r for r in keycloak.requests if str(r.url) == TOKEN_URL)
    assert b"grant_type=client_credentials" in token_request.content


@pytest.mark.parametrize(
    "answer",
    [
        lambda _: httpx.Response(500),
        lambda _: httpx.Response(403),
        lambda r: (_ for _ in ()).throw(httpx.ConnectError("down", request=r)),
    ],
)
async def test_failures_are_service_unavailable_and_log_no_personal_data(answer: Handler):
    keycloak = Keycloak({("POST", "/users"): answer})
    with capture_logs() as logs, pytest.raises(KimokoError) as error:
        await _client(keycloak).create_account(EMAIL)
    assert error.value.code is ErrorCode.SERVICE_UNAVAILABLE
    assert logs
    assert all(entry["event"] == "keycloak_admin_failed" for entry in logs)
    rendered = repr(logs)
    for secret in (EMAIL, EMAIL.lower(), "s3cr3t", "token-1"):
        assert secret not in rendered
