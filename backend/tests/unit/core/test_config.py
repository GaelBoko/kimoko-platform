"""core.config against infra/compose/.env.example (DEPLOYMENT.md §8, ARCHITECTURE.md §3.3)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pydantic_settings import BaseSettings

from kimoko.core.config import (
    PROCESS_SETTINGS,
    ApiSettings,
    ConfigurationError,
    MigrateSettings,
    PublicApiSettings,
    PublisherSettings,
    WorkerSettings,
    environment_variables,
    load,
    secret_lines,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
ENV_EXAMPLE = REPO_ROOT / "infra" / "compose" / ".env.example"
COMPOSE_SECTION = "# Docker Compose (développement)"
_VARIABLE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")
_ONLY = re.compile(r"\[UNIQUEMENT\s+([A-Za-z0-9_-]+)")
SECRET_VALUE = "s3cr3t-value-never-logged"
ALL_CLASSES = (ApiSettings, WorkerSettings, PublisherSettings, PublicApiSettings, MigrateSettings)
PRIVATE_PREFIXES = (
    "PRIVATE_",
    "S3_PRIVATE_",
    "OPENBAO_",
    "KEY_",
    "LOCAL_MASTER_KEY",
    "MIGRATION_",
    "PUBLIC_DATABASE_WRITER_",
    "S3_PUBLIC_WRITER_",
    "ACTION_TOKEN_",
    "KEYCLOAK_ADMIN_",
)


def _process_section() -> str:
    """The part of .env.example read by Kimoko processes (before the Compose-only section)."""
    text = ENV_EXAMPLE.read_text(encoding="utf-8")
    assert COMPOSE_SECTION in text
    return text.split(COMPOSE_SECTION, 1)[0]


def _example_values() -> dict[str, str]:
    values = {}
    for line in _process_section().splitlines():
        match = _VARIABLE.match(line.strip())
        if match:
            values[match.group(1)] = match.group(2)
    return values


def _only_markers() -> dict[str, str]:
    """Variable -> the only process allowed to receive it ([UNIQUEMENT x] comment above it)."""
    markers: dict[str, str] = {}
    pending: str | None = None
    for line in _process_section().splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            found = _ONLY.search(stripped)
            if found:
                pending = found.group(1)
            elif stripped.startswith("# ---"):
                pending = None
            continue
        match = _VARIABLE.match(stripped)
        if match and pending:
            markers[match.group(1)] = pending
        elif not stripped:
            pending = None
    return markers


def test_env_example_has_no_missing_or_orphan_variable():
    declared = frozenset().union(*(environment_variables(c) for c in ALL_CLASSES))
    documented = frozenset(_example_values())
    assert sorted(declared - documented) == [], "variables read but not documented"
    assert sorted(documented - declared) == [], "variables documented but read by no process"


def test_only_variables_belong_to_their_process():
    markers = _only_markers()
    assert len(markers) >= 9
    for variable, process in markers.items():
        owner = PROCESS_SETTINGS[process]
        readers = [c.__name__ for c in ALL_CLASSES if variable in environment_variables(c)]
        assert readers == [owner.__name__], f"{variable} must only be read by {process}"


def test_public_api_reads_no_private_variable():
    leaked = [
        name
        for name in environment_variables(PublicApiSettings)
        if name.startswith(PRIVATE_PREFIXES)
    ]
    assert leaked == []


def test_secrets_exist_only_as_files():
    for settings_class in ALL_CLASSES:
        for name, info in settings_class.model_fields.items():
            if "SecretStr" in repr(info.annotation):
                assert name.endswith("_file"), f"{settings_class.__name__}.{name}"


@pytest.fixture
def process_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Environment of .env.example with every /run/secrets/x pointing to a temporary file."""
    for name in {*_example_values(), "PRIVATE_DATABASE_PASSWORD"}:
        monkeypatch.delenv(name, raising=False)
    for name, value in _example_values().items():
        if value.startswith("/run/secrets/"):
            secret = tmp_path / value.rsplit("/", 1)[1]
            secret.write_text(f"{SECRET_VALUE}-{secret.name}\n", encoding="utf-8")
            value = str(secret)
        monkeypatch.setenv(name, value)
    return tmp_path


@pytest.mark.parametrize("settings_class", ALL_CLASSES)
def test_every_process_starts_with_the_example(
    process_env: Path, settings_class: type[BaseSettings]
):
    settings = load(settings_class)
    assert SECRET_VALUE not in repr(settings)
    assert SECRET_VALUE not in str(settings.model_dump())


def test_secret_file_content_is_read(process_env: Path):
    settings = load(ApiSettings)
    assert settings.private_database_password_file.get_secret_value() == (
        f"{SECRET_VALUE}-private_database_password"
    )
    assert settings.upload_limits.import_zip == 1_073_741_824
    assert settings.rate_limits.public_search == "60/minute/ip"


def test_plain_secret_variable_is_never_read(process_env: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("PRIVATE_DATABASE_PASSWORD_FILE")
    monkeypatch.setenv("PRIVATE_DATABASE_PASSWORD", SECRET_VALUE)
    with pytest.raises(ConfigurationError, match="PRIVATE_DATABASE_PASSWORD_FILE") as excinfo:
        load(ApiSettings)
    assert SECRET_VALUE not in str(excinfo.value)


def test_unreadable_or_empty_secret_file(process_env: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CURSOR_HMAC_KEY_FILE", str(process_env / "absent"))
    with pytest.raises(ConfigurationError, match="CURSOR_HMAC_KEY_FILE"):
        load(PublicApiSettings)
    (process_env / "empty").write_text("\n", encoding="utf-8")
    monkeypatch.setenv("CURSOR_HMAC_KEY_FILE", str(process_env / "empty"))
    with pytest.raises(ConfigurationError, match="empty"):
        load(PublicApiSettings)


def test_invalid_json_limits_do_not_echo_values(process_env: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RATE_LIMITS", '{"public_search": "lots-of-CANARY"}')
    with pytest.raises(ConfigurationError) as excinfo:
        load(PublicApiSettings)
    assert "CANARY" not in str(excinfo.value)


def test_openbao_provider_requires_its_token(process_env: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("KEY_PROVIDER", "openbao")
    monkeypatch.delenv("OPENBAO_TOKEN_FILE")
    with pytest.raises(ConfigurationError, match="OPENBAO_TOKEN_FILE"):
        load(WorkerSettings)


def test_unknown_environment_is_refused(process_env: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("KIMOKO_ENVIRONMENT", "production")
    with pytest.raises(ConfigurationError, match="KIMOKO_ENVIRONMENT"):
        load(MigrateSettings)


def test_worker_requires_queue_variables(process_env: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("CLAMAV_HOST")
    settings = load(WorkerSettings)
    settings.require("smtp_host", "s3_orphan_sweeper_access_key_file")
    with pytest.raises(ConfigurationError, match="CLAMAV_HOST"):
        settings.require("clamav_host")


def test_secret_lines_support_rotation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from pydantic import SecretStr

    assert secret_lines(SecretStr("current\n\n previous \n")) == (b"current", b"previous")
