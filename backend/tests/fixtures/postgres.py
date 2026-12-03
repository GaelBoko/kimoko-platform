"""PostgreSQL 16 initialised by the real infra/postgres/init scripts, and Alembic helpers.

The container has the roles, databases and pg_hba.conf of production (ADR 0010); the superuser
may connect over TCP only because KIMOKO_INIT_ALLOW_SUPERUSER_TCP=1 (Testcontainers needs it).
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from testcontainers.community.postgres import PostgresContainer

# Same image as infra/compose/docker-compose.yml.
POSTGRES_IMAGE = (
    "postgres:16@sha256:ce81150802644ddfac1db4da9e63be6f2a3818aa6ee98a7a28838aeea65dc37a"
)
BACKEND = Path(__file__).resolve().parents[2]
INIT_DIR = BACKEND.parent / "infra" / "postgres" / "init"
ALEMBIC_INI = BACKEND / "alembic.ini"
ROLES = ("app_owner", "app_rw", "publisher_writer", "public_reader", "keycloak")


@dataclass(frozen=True)
class KimokoPostgres:
    host: str
    port: int
    passwords: dict[str, str]
    password_files: dict[str, Path]

    def dsn(self, role: str, database: str) -> str:
        return f"postgresql://{role}:{self.passwords[role]}@{self.host}:{self.port}/{database}"


@pytest.fixture(scope="session")
def kimoko_postgres(tmp_path_factory: pytest.TempPathFactory) -> Iterator[KimokoPostgres]:
    secret_dir = tmp_path_factory.mktemp("pg-secrets")
    passwords = {role: secrets.token_urlsafe(24) for role in ROLES}
    files = {}
    for role, password in passwords.items():
        files[role] = secret_dir / role
        files[role].write_text(password, encoding="utf-8")
    container = (
        PostgresContainer(POSTGRES_IMAGE, driver=None)
        .with_volume_mapping(str(INIT_DIR), "/docker-entrypoint-initdb.d", "ro")
        .with_volume_mapping(str(secret_dir), "/run/kimoko-secrets", "ro")
        .with_env("KIMOKO_INIT_ALLOW_SUPERUSER_TCP", "1")
    )
    for role in ROLES:
        container = container.with_env(
            f"KIMOKO_INIT_{role.upper()}_PASSWORD_FILE", f"/run/kimoko-secrets/{role}"
        )
    with container:
        yield KimokoPostgres(
            host=container.get_container_host_ip(),
            port=int(container.get_exposed_port(5432)),
            passwords=passwords,
            password_files=files,
        )


def alembic(pg: KimokoPostgres, tree: str, action: str, revision: str) -> None:
    """`alembic -n <tree> upgrade|downgrade <revision>` in the `migrate` environment.

    The variables exist only during the call, so they never leak into other tests.
    """
    with pytest.MonkeyPatch.context() as env:
        env.setenv("KIMOKO_ENVIRONMENT", "test")
        env.setenv(
            "MIGRATION_DATABASE_URL", f"postgresql://app_owner@{pg.host}:{pg.port}/kimoko_private"
        )
        env.setenv("MIGRATION_DATABASE_PASSWORD_FILE", str(pg.password_files["app_owner"]))
        config = Config(str(ALEMBIC_INI), ini_section=tree)
        getattr(command, action)(config, revision)


@pytest.fixture
def kimoko_postgres_at_head(kimoko_postgres: KimokoPostgres) -> KimokoPostgres:
    """Both trees at head; cheap when they already are (other tests may downgrade them)."""
    for tree in ("private", "public"):
        alembic(kimoko_postgres, tree, "upgrade", "head")
    return kimoko_postgres
