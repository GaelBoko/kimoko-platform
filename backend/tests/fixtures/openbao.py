"""OpenBao in dev mode (same pinned image as infra/compose; the transit engine enabled)."""

from __future__ import annotations

import secrets
import time
from collections.abc import Iterator
from dataclasses import dataclass

import httpx
import pytest
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy

OPENBAO_IMAGE = (
    "openbao/openbao:2.1@sha256:af40ca17625ec44aa1ffe3698f85162d71d9cc97adc9e97821ef393ac94b6e42"
)


@dataclass(frozen=True)
class KimokoOpenBao:
    address: str
    token: str


@pytest.fixture(scope="session")
def kimoko_openbao() -> Iterator[KimokoOpenBao]:
    token = secrets.token_urlsafe(24)
    container = (
        DockerContainer(OPENBAO_IMAGE)
        .with_env("SKIP_SETCAP", "true")
        .with_env("BAO_DISABLE_MLOCK", "true")
        .with_command(f"server -dev -dev-listen-address=0.0.0.0:8200 -dev-root-token-id={token}")
        .with_exposed_ports(8200)
        .waiting_for(LogMessageWaitStrategy("Development mode"))
    )
    with container:
        address = f"http://{container.get_container_host_ip()}:{container.get_exposed_port(8200)}"
        headers = {"X-Vault-Token": token}
        for _ in range(30):  # listener up after the banner
            try:
                response = httpx.post(
                    f"{address}/v1/sys/mounts/transit", json={"type": "transit"}, headers=headers
                )
                if response.status_code in (200, 204):
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        else:
            pytest.fail("OpenBao did not start")
        yield KimokoOpenBao(address, token)
