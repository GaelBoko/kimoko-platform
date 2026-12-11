"""The one door through which an object leaves the archive: the account `svc-orphan-sweeper`,
alone allowed to bypass the retention (ADR 0028). It lists and deletes, and reads no content."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from typing import TYPE_CHECKING

import aioboto3
from aiobotocore.config import AioConfig

from kimoko.modules.storage.domain.orphans import ArchiveVersion

if TYPE_CHECKING:
    from types_aiobotocore_s3.client import S3Client

__all__ = ["S3ArchiveSweeper"]


class S3ArchiveSweeper:
    def __init__(self, *, endpoint: str, bucket: str, access_key: str, secret_key: str) -> None:
        self._endpoint = endpoint
        self._bucket = bucket
        self._session = aioboto3.Session(
            aws_access_key_id=access_key, aws_secret_access_key=secret_key, region_name="us-east-1"
        )
        self._config = AioConfig(s3={"addressing_style": "path"}, retries={"max_attempts": 3})

    def _client(self) -> AbstractAsyncContextManager[S3Client]:
        return self._session.client("s3", endpoint_url=self._endpoint, config=self._config)

    async def versions(self) -> AsyncIterator[ArchiveVersion]:
        """Every object version of the archive (delete markers hold no content: ignored)."""
        async with self._client() as client:
            pages = client.get_paginator("list_object_versions").paginate(Bucket=self._bucket)
            async for page in pages:
                for entry in page.get("Versions", []):
                    yield ArchiveVersion(entry["Key"], entry["VersionId"], entry["LastModified"])

    async def delete_version(self, version: ArchiveVersion) -> None:
        """Delete this version only: one written since under the same key is untouched."""
        async with self._client() as client:
            await client.delete_object(
                Bucket=self._bucket,
                Key=version.key,
                VersionId=version.version_id,
                BypassGovernanceRetention=True,
            )
