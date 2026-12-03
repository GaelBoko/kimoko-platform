"""Disposable Keycloak with the real realm (infra/keycloak/realm-kimoko.json), and an in-memory
identity provider for the use cases.

The container is the image of infra/compose/docker-compose.yml in `start-dev` mode (embedded
database): only the realm matters here, and its client `kimoko-admin` gets a random secret.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr
from testcontainers.core.container import DockerContainer

from kimoko.core import ids
from kimoko.modules.identity.api import IdentityAccount, KeycloakAdminSettings

KEYCLOAK_IMAGE = (
    "quay.io/keycloak/keycloak:26.0"
    "@sha256:09a381c715ab0b111835b70f2905955274843a219c6f27efb348e4d9f4086858"
)
REALM_FILE = Path(__file__).resolve().parents[3] / "infra" / "keycloak" / "realm-kimoko.json"
_STARTUP_SECONDS = 180


@dataclass(frozen=True)
class KimokoKeycloak:
    base_url: str
    admin_settings: KeycloakAdminSettings


@pytest.fixture(scope="session")
def kimoko_keycloak() -> Iterator[KimokoKeycloak]:
    secret = secrets.token_urlsafe(24)
    container = (
        DockerContainer(KEYCLOAK_IMAGE)
        .with_command("start-dev --import-realm")
        .with_volume_mapping(str(REALM_FILE), "/opt/keycloak/data/import/realm-kimoko.json", "ro")
        .with_env("KIMOKO_KEYCLOAK_ADMIN_CLIENT_SECRET", secret)
        .with_env("KIMOKO_APP_URL", "https://app.kimoko.localhost")
        .with_exposed_ports(8080)
    )
    with container:
        base = f"http://{container.get_container_host_ip()}:{container.get_exposed_port(8080)}"
        deadline = time.monotonic() + _STARTUP_SECONDS
        while True:
            try:
                ready = httpx.get(f"{base}/realms/kimoko", timeout=2).status_code == 200
            except httpx.HTTPError:
                ready = False
            if ready:
                break
            if time.monotonic() > deadline:
                raise TimeoutError("keycloak did not start")
            time.sleep(1)
        yield KimokoKeycloak(
            base_url=base,
            admin_settings=KeycloakAdminSettings(
                base_url=base,
                realm="kimoko",
                client_id="kimoko-admin",
                client_secret=SecretStr(secret),
            ),
        )


@dataclass
class InMemoryIdentityProvider:
    """`IdentityProvider` double: accounts by e-mail, setup e-mails sent, `mfa-required` group."""

    accounts: dict[str, IdentityAccount] = field(default_factory=dict)
    setup_emails: list[str] = field(default_factory=list)
    mfa_required: set[str] = field(default_factory=set)

    async def find_account(self, email: str) -> IdentityAccount | None:
        return self.accounts.get(email.casefold())

    async def create_account(self, email: str) -> IdentityAccount:
        key = email.casefold()
        if key not in self.accounts:
            self.accounts[key] = IdentityAccount(
                subject=str(ids.new_id()), email=email, needs_setup=True
            )
        return self.accounts[key]

    async def send_setup_email(self, subject: str) -> None:
        self.setup_emails.append(subject)

    async def require_second_factor(self, subject: str, *, required: bool) -> None:
        if required:
            self.mfa_required.add(subject)
        else:
            self.mfa_required.discard(subject)


@pytest.fixture
def identity_provider() -> InMemoryIdentityProvider:
    return InMemoryIdentityProvider()
