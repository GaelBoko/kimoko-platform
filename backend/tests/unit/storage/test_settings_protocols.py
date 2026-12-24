"""`object_store` and `key_provider` take any settings with the right attributes (E11.3b1).

`worker-publisher` passes its `PublisherSettings`, which `storage` may not name (rule
`publisher-only`); the three settings classes must satisfy the protocols (checked by mypy on this
file: `uv run mypy tests/unit/storage/test_settings_protocols.py`).
"""

from __future__ import annotations

from pydantic import SecretStr

from kimoko.core.config import ApiSettings, PublisherSettings, WorkerSettings
from kimoko.modules.storage.api import (
    KeySettings,
    LocalKeyProvider,
    PrivateStorageSettings,
    key_provider,
    object_store,
)


def _static_check(api: ApiSettings, worker: WorkerSettings, publisher: PublisherSettings) -> None:
    """Never run: mypy refuses it if a settings class stops satisfying a protocol."""
    stores: list[PrivateStorageSettings] = [api, worker, publisher]
    keys: list[KeySettings] = [api, worker, publisher]
    assert stores
    assert keys


class _PublisherLike:
    """The attributes of `PublisherSettings` the two functions read: no presign endpoint."""

    s3_endpoint = "http://minio:9000/"
    kimoko_storage_bucket_working = "working"
    kimoko_storage_bucket_archive = "archive"
    kimoko_storage_bucket_derivatives = "derivatives"
    key_provider = "local"
    openbao_addr: str | None = None
    openbao_token_file: SecretStr | None = None

    def __init__(self) -> None:
        self.s3_private_access_key_file = SecretStr("access")
        self.s3_private_secret_key_file = SecretStr("secret")
        self.local_master_key_file: SecretStr | None = SecretStr("k" * 64)


def test_settings_without_a_presign_endpoint_sign_against_the_internal_one() -> None:
    store = object_store(_PublisherLike())

    assert store._endpoint == "http://minio:9000"
    assert store._presign_endpoint == "http://minio:9000"


def test_the_local_key_provider_is_built_from_any_settings() -> None:
    provider = key_provider(_PublisherLike())  # type: ignore[arg-type]

    assert isinstance(provider, LocalKeyProvider)
