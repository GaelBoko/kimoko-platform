"""The bucket `public` seen by its reader account (DEP-12; E11.4b, ADR 0075).

No anonymous policy exists on the bucket: a public file is reached by a short presigned URL,
signed on the address the browser uses (`S3_PRESIGN_ENDPOINT`). The word positions are read here
and returned by the API itself (API_SPECIFICATION.md §10.1: `200`).
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import TYPE_CHECKING, Final

import aioboto3
from aiobotocore.config import AioConfig
from botocore.exceptions import ClientError

if TYPE_CHECKING:
    from types_aiobotocore_s3.client import S3Client

__all__ = ["PRESIGN_TTL_SECONDS", "PublicReaderBucket"]

PRESIGN_TTL_SECONDS: Final = 300
_MISSING: Final = frozenset({"404", "NoSuchKey", "NotFound"})
MAX_POSITIONS_BYTES: Final = 20 * 1024 * 1024  # as the publisher's limit on positions


class PublicReaderBucket:
    def __init__(
        self,
        *,
        endpoint: str,
        presign_endpoint: str,
        bucket: str,
        access_key: str,
        secret_key: str,
    ) -> None:
        self.name = bucket
        self._endpoint = endpoint
        self._presign_endpoint = presign_endpoint
        self._session = aioboto3.Session(
            aws_access_key_id=access_key, aws_secret_access_key=secret_key, region_name="us-east-1"
        )
        self._config = AioConfig(
            s3={"addressing_style": "path"},
            signature_version="s3v4",  # an expiry relative to the signature (X-Amz-Expires)
            retries={"max_attempts": 2},
        )

    def _client(self, endpoint: str) -> AbstractAsyncContextManager[S3Client]:
        return self._session.client("s3", endpoint_url=endpoint, config=self._config)

    async def presign(self, key: str) -> str:
        async with self._client(self._presign_endpoint) as client:
            url: str = await client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.name, "Key": key},
                ExpiresIn=PRESIGN_TTL_SECONDS,
            )
        return url

    async def read(self, key: str) -> bytes | None:
        """The object, or None when it is missing or larger than the positions limit."""
        async with self._client(self._endpoint) as client:
            try:
                found = await client.get_object(Bucket=self.name, Key=key)
            except ClientError as error:
                if str(error.response.get("Error", {}).get("Code", "")) in _MISSING:
                    return None
                raise
            if found.get("ContentLength", 0) > MAX_POSITIONS_BYTES:
                return None
            async with found["Body"] as body:
                data: bytes = await body.read()
        return data

    async def check(self) -> None:
        async with self._client(self._endpoint) as client:
            await client.head_bucket(Bucket=self.name)
