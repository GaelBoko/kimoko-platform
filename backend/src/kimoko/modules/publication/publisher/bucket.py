"""The bucket `public`, seen by its writer account `svc-public-writer` (DEP-12, INV-3).

A client of its own rather than the private `ObjectStore` of `storage`: the public credentials
must not reach any code outside the publisher (`publisher-only`). No anonymous policy exists on
the bucket (DEP-12): `public-api` serves its objects.
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import TYPE_CHECKING, Final

import aioboto3
from aiobotocore.config import AioConfig
from botocore.exceptions import ClientError

if TYPE_CHECKING:
    from types_aiobotocore_s3.client import S3Client

__all__ = ["PublicBucket"]

_EXISTS: Final = frozenset({"PreconditionFailed", "412"})
_MISSING: Final = frozenset({"404", "NoSuchKey", "NotFound"})


class PublicBucket:
    def __init__(self, *, endpoint: str, bucket: str, access_key: str, secret_key: str) -> None:
        self._endpoint = endpoint
        self.name = bucket
        self._session = aioboto3.Session(
            aws_access_key_id=access_key, aws_secret_access_key=secret_key, region_name="us-east-1"
        )
        self._config = AioConfig(s3={"addressing_style": "path"}, retries={"max_attempts": 3})

    def _client(self) -> AbstractAsyncContextManager[S3Client]:
        return self._session.client("s3", endpoint_url=self._endpoint, config=self._config)

    async def put(self, key: str, data: bytes, *, content_type: str) -> bool:
        """Writes the object unless the key exists; False when it was already there. The key
        holds the hash of the content (`keys.public_object_key`), so an existing object is the
        same content: a replayed job writes nothing twice."""
        async with self._client() as client:
            try:
                await client.put_object(
                    Bucket=self.name,
                    Key=key,
                    Body=data,
                    ContentType=content_type,
                    IfNoneMatch="*",
                )
            except ClientError as error:
                if _code(error) in _EXISTS:
                    return False
                raise
        return True

    async def exists(self, key: str) -> bool:
        async with self._client() as client:
            try:
                await client.head_object(Bucket=self.name, Key=key)
            except ClientError as error:
                if _code(error) in _MISSING:
                    return False
                raise
        return True

    async def delete(self, key: str) -> None:
        """Idempotent: deleting a missing key is not an error (S3 semantics)."""
        async with self._client() as client:
            await client.delete_object(Bucket=self.name, Key=key)

    async def list_keys(self, prefix: str) -> list[str]:
        """Every key under `prefix` (one organisation: `{organization_id}/`), for the rebuild."""
        keys: list[str] = []
        async with self._client() as client:
            paginator = client.get_paginator("list_objects_v2")
            async for page in paginator.paginate(Bucket=self.name, Prefix=prefix):
                keys.extend(item["Key"] for item in page.get("Contents", []) if "Key" in item)
        return keys

    async def check(self) -> None:
        """At start-up: the bucket exists and the account reaches it (ARCHITECTURE.md §3.3)."""
        async with self._client() as client:
            await client.list_objects_v2(Bucket=self.name, MaxKeys=1)


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))
