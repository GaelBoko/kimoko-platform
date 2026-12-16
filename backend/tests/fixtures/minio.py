"""MinIO for storage tests: the image built from `infra/minio` (ADR 0010; upstream publishes none).

The image is `make dev`'s: tests skip when it was never built. Three buckets are created, the
archive one with Object Lock (infra/minio/init.sh creates the real ones).
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from dataclasses import dataclass

import boto3
import pytest
from botocore.config import Config
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy

MINIO_IMAGE = "kimoko-minio:RELEASE.2025-10-15T17-29-55Z"  # as in infra/compose/docker-compose.yml
BUCKETS = {"working": "t-working", "archive": "t-archive", "derivatives": "t-derivatives"}


@dataclass(frozen=True)
class KimokoMinio:
    endpoint: str
    access_key: str
    secret_key: str
    buckets: dict[str, str]
    container_id: str = ""  # to run `mc` or the init script next to it

    def client(self):  # type: ignore[no-untyped-def]
        return boto3.client(
            "s3",
            endpoint_url=self.endpoint,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            region_name="us-east-1",
            config=Config(s3={"addressing_style": "path"}),
        )


@pytest.fixture(scope="session")
def kimoko_minio() -> Iterator[KimokoMinio]:
    import docker

    try:
        docker.from_env().images.get(MINIO_IMAGE)
    except Exception:
        pytest.skip(f"image {MINIO_IMAGE} not built (run `make dev` once)")
    # token_hex: a urlsafe token may start with "-", which `mc` reads as an option.
    user, password = "kimoko-test", secrets.token_hex(24)
    container = (
        DockerContainer(MINIO_IMAGE)
        .with_env("MINIO_ROOT_USER", user)
        .with_env("MINIO_ROOT_PASSWORD", password)
        .with_command("server /data")
        .with_exposed_ports(9000)
        .waiting_for(LogMessageWaitStrategy("API:"))
    )
    with container:
        endpoint = f"http://{container.get_container_host_ip()}:{container.get_exposed_port(9000)}"
        minio = KimokoMinio(endpoint, user, password, BUCKETS, container.get_wrapped_container().id)
        client = minio.client()
        for kind, name in BUCKETS.items():
            client.create_bucket(Bucket=name, ObjectLockEnabledForBucket=kind == "archive")
        yield minio
