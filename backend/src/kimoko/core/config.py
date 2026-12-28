"""Process configuration (DEPLOYMENT.md §8, ARCHITECTURE.md §3.3, §7).

One class per process, each declaring only the variables that process may receive (least
privilege): a variable not declared by a class is never read; a required variable that is absent
prevents start-up. Secrets exist **only** as `<NAME>_FILE` variables pointing to a mounted file
(DEP-07, DEP-08): there is no plain-text variant to fall back to. The file is read at start-up
into a `SecretStr`, never logged.

`infra/compose/.env.example` is checked against these classes (tests/unit/core/test_config.py).
"""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final, Literal, Self

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PositiveInt,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigurationError(RuntimeError):
    """Missing or inconsistent configuration: the process must not start."""


class Environment(StrEnum):
    DEV = "dev"
    TEST = "test"
    STAGING = "staging"
    PROD = "prod"


def _read_secret_file(value: object) -> object:
    if isinstance(value, SecretStr) or value is None:
        return value
    path = Path(str(value))
    try:
        content = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        # The path is not secret; the content never appears in an error.
        raise ValueError(f"secret file unreadable: {path}") from exc
    if not content:
        raise ValueError(f"secret file empty: {path}")
    return SecretStr(content)


SecretFile = Annotated[SecretStr, BeforeValidator(_read_secret_file)]
"""A `<NAME>_FILE` variable: a path in the environment, the file content in the setting."""


def secret_lines(secret: SecretStr) -> tuple[bytes, ...]:
    """Keys of a rotating secret file: first line signs, every line verifies (DEPLOYMENT §8.3)."""
    lines = [line.strip() for line in secret.get_secret_value().splitlines()]
    return tuple(line.encode("utf-8") for line in lines if line)


# --- JSON variables ------------------------------------------------------------------------

_RATE = re.compile(r"^\d+/(second|minute|hour|day)(/ip)?$")


class UploadLimits(BaseModel):
    """Maximum sizes in bytes per usage (SECURITY_MODEL.md §12.2)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    block_image: PositiveInt
    block_pdf: PositiveInt
    block_audio: PositiveInt
    import_office: PositiveInt
    import_pdf: PositiveInt
    import_zip: PositiveInt
    consent_proof: PositiveInt


class RateLimits(BaseModel):
    """Application rate limits `<count>/<period>[/ip]` (API_SPECIFICATION.md §10.4)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    public_search: str
    public_get: str
    public_reports: str
    oai: str
    private_per_user: str
    archive_preview: str

    @field_validator("*")
    @classmethod
    def _rate(cls, value: str) -> str:
        if not _RATE.fullmatch(value):
            raise ValueError("expected <count>/<second|minute|hour|day>[/ip]")
        return value


# --- Groups of variables -------------------------------------------------------------------


class _Settings(BaseSettings):
    model_config = SettingsConfigDict(
        case_sensitive=False, extra="ignore", env_ignore_empty=True, frozen=True
    )

    kimoko_environment: Environment
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # Empty in development: OpenTelemetry export starts with supervision (E13).
    otel_exporter_otlp_endpoint: AnyHttpUrl | None = None


class _PublicUrls(_Settings):
    kimoko_public_url: AnyHttpUrl
    kimoko_app_url: AnyHttpUrl


class _PrivateDatabase(_Settings):
    private_database_url: str
    private_database_password_file: SecretFile


class _ObjectStorage(_Settings):
    s3_endpoint: AnyHttpUrl


class _Presign(_Settings):
    s3_presign_endpoint: AnyHttpUrl


class _PrivateBuckets(_Settings):
    kimoko_storage_bucket_working: str
    kimoko_storage_bucket_archive: str
    kimoko_storage_bucket_derivatives: str
    s3_private_access_key_file: SecretFile
    s3_private_secret_key_file: SecretFile


class _KeyProvider(_Settings):
    """Envelope encryption keys (SEC-05): OpenBao, or `LocalKeyProvider` in dev and pilot."""

    key_provider: Literal["openbao", "local"]
    openbao_addr: AnyHttpUrl | None = None
    openbao_token_file: SecretFile | None = None
    local_master_key_file: SecretFile | None = None

    @model_validator(mode="after")
    def _provider_complete(self) -> Self:
        if self.key_provider == "openbao" and (
            self.openbao_addr is None or self.openbao_token_file is None
        ):
            raise ValueError("KEY_PROVIDER=openbao requires OPENBAO_ADDR and OPENBAO_TOKEN_FILE")
        if self.key_provider == "local" and self.local_master_key_file is None:
            raise ValueError("KEY_PROVIDER=local requires LOCAL_MASTER_KEY_FILE")
        return self


# --- One class per process -----------------------------------------------------------------


class ApiSettings(
    _PublicUrls, _PrivateDatabase, _ObjectStorage, _Presign, _PrivateBuckets, _KeyProvider
):
    """Private API (`api`)."""

    kimoko_api_url: AnyHttpUrl
    oidc_issuer: AnyHttpUrl
    oidc_audience: str
    # Internal address of the realm key set (the issuer URL is public, behind the proxy).
    oidc_jwks_url: AnyHttpUrl
    oidc_jwks_cache_seconds: PositiveInt = 300
    # H-26 (ADR 0014): `acr` values attesting a second factor (Keycloak LoA names, DEP-14).
    oidc_mfa_acr_values: frozenset[str] = frozenset({"mfa"})
    # Keycloak administration API (internal address), account creation and the `mfa-required`
    # group (E1.5c, SECURITY_MODEL §4.4).
    keycloak_admin_url: AnyHttpUrl
    keycloak_admin_realm: str = "kimoko"
    keycloak_admin_client_id: str
    keycloak_admin_client_secret_file: SecretFile
    action_token_hmac_key_file: SecretFile
    cursor_hmac_key_file: SecretFile
    smtp_host: str
    smtp_port: int = Field(ge=1, le=65535)
    smtp_user: str
    smtp_password_file: SecretFile
    mail_from: str
    upload_limits: UploadLimits
    rate_limits: RateLimits
    preview_pool_size: PositiveInt = 2
    preview_timeout_seconds: PositiveInt = 10
    # ADR 0034: total clear size of the files of one page; `PAGE_TOO_LARGE` beyond. Measured: past
    # 100 MiB the preview overruns 10 s or 1 GB of memory.
    archive_max_page_bytes: PositiveInt = 50 * 1024 * 1024


class WorkerSettings(_PrivateDatabase, _ObjectStorage, _Presign, _PrivateBuckets, _KeyProvider):
    """Private workers (`worker-default`, `worker-ingest`).

    Queue-specific variables are optional here and required by the queue that uses them
    (`require`): the ingest worker never receives SMTP or orphan-sweeper credentials.
    """

    worker_concurrency: PositiveInt = 4
    # worker-ingest
    clamav_host: str | None = None
    clamav_port: int | None = Field(default=None, ge=1, le=65535)
    # Transcription (E6.1d, ADR 0042): the model is embedded in the image, never downloaded.
    whisper_model: str = "small"
    whisper_model_dir: str | None = None
    # worker-default
    smtp_host: str | None = None
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_user: str | None = None
    smtp_password_file: SecretFile | None = None
    mail_from: str | None = None
    # Links of the notification e-mails (E2.6b).
    kimoko_app_url: AnyHttpUrl | None = None
    # worker-default, task storage.orphan_sweep only (ADR 0006). Off by default: it must stay off
    # after the database is restored from a backup (ADR 0037).
    orphan_sweep_enabled: bool = False
    s3_orphan_sweeper_access_key_file: SecretFile | None = None
    s3_orphan_sweeper_secret_key_file: SecretFile | None = None
    # worker-default, task storage.working_purge: removes unused files of `working` (ADR 0038).
    working_purge_enabled: bool = False
    # worker-default, task storage.fixity_sweep (E13.2a, ADR 0092): on by default. The replica is
    # checked only if its bucket is named; it is read with `svc-fixity-reader` (read only), on its
    # own endpoint or, when empty, on `S3_ENDPOINT`.
    fixity_sweep_enabled: bool = True
    kimoko_storage_bucket_archive_replica: str | None = None
    s3_replica_endpoint: AnyHttpUrl | None = None
    s3_fixity_reader_access_key_file: SecretFile | None = None
    s3_fixity_reader_secret_key_file: SecretFile | None = None

    def require(self, *fields: str) -> None:
        missing = [name.upper() for name in fields if getattr(self, name) is None]
        if missing:
            raise ConfigurationError(f"missing variables for this worker: {', '.join(missing)}")


class PublisherSettings(
    _PublicUrls, _PrivateDatabase, _ObjectStorage, _PrivateBuckets, _KeyProvider
):
    """`worker-publisher`: the only process writing to the public zone (INV-3, ADR 0003).

    No antivirus: the public copy replays `security.formats` and `hidden_metadata.strip` on
    files already scanned at upload (ADR 0069, ADR 0071); networks `private` and `public` only.
    """

    worker_concurrency: PositiveInt = 4
    public_database_writer_url: str
    public_database_writer_password_file: SecretFile
    kimoko_storage_bucket_public: str
    s3_public_writer_access_key_file: SecretFile
    s3_public_writer_secret_key_file: SecretFile
    # DEP-09: internal purge point of the cache in front of the public zone. None while no cache
    # is deployed (ADR 0071): the purge is then only logged.
    public_cache_purge_url: AnyHttpUrl | None = None


class PublicApiSettings(_PublicUrls, _ObjectStorage, _Presign):
    """Public read-only API (`public-api`): no private variable at all (INV-3, ADR 0003)."""

    public_database_reader_url: str
    public_database_reader_password_file: SecretFile
    kimoko_storage_bucket_public: str
    s3_public_reader_access_key_file: SecretFile
    s3_public_reader_secret_key_file: SecretFile
    cursor_hmac_key_file: SecretFile
    # ADR 0086: signs the anti-robot tokens of the public report form; public-api only.
    report_challenge_key_file: SecretFile
    rate_limits: RateLimits
    # The proxies whose X-Forwarded-For gives the client address counted by the rate limits
    # (ADR 0074); `public-api` is reached through the proxy only. Passed to uvicorn by the CLI.
    forwarded_allow_ips: str = "127.0.0.1"
    # OAI-PMH `Identify` (ADR 0077): the protocol requires a name and an administrator address.
    kimoko_oai_repository_name: str = Field(default="Kimoko", min_length=1, max_length=200)
    kimoko_oai_admin_email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)


class MigrateSettings(_Settings):
    """`migrate`: `app_owner` on both databases; the tree chooses the database."""

    migration_database_url: str
    migration_database_password_file: SecretFile


class AuditSettings(_PrivateDatabase):
    """`audit verify`: the private database as `app_rw`, nothing else (least privilege, E2.2a).

    Not a process: an operator command run in the `api` container, which has these variables.
    """


class CanarySettings(_PrivateDatabase, _ObjectStorage, _PrivateBuckets, _KeyProvider):
    """`bootstrap-canary` (E11.8, SEC-19): the private database as `app_rw`, the private buckets
    and the keys, to archive the canary page. Not a process: an operator command run in the `api`
    container, which has these variables."""


class EnvironmentSettings(_Settings):
    """Environment and logging only: commands guarded by the environment (`seed-dev`, DEP-19).

    Not a process: it reads a subset of every process's variables.
    """


PROCESS_SETTINGS: Final[dict[str, type[_Settings]]] = {
    "api": ApiSettings,
    "worker-default": WorkerSettings,
    "worker-ingest": WorkerSettings,
    "worker-publisher": PublisherSettings,
    "public-api": PublicApiSettings,
    "migrate": MigrateSettings,
}


def environment_variables(settings_class: type[BaseSettings]) -> frozenset[str]:
    """Names of the environment variables a settings class reads."""
    return frozenset(name.upper() for name in settings_class.model_fields)


def load[S: BaseSettings](settings_class: type[S]) -> S:
    """Read the configuration of a process from its environment, or refuse to start."""
    try:
        return settings_class()
    except ValidationError as exc:
        # Field names and messages only: never the submitted values (include_input=False).
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']).upper() or '-'}: {err['msg']}"
            for err in exc.errors(include_input=False, include_url=False)
        )
        raise ConfigurationError(f"invalid configuration: {problems}") from None
