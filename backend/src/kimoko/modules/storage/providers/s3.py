"""S3 adapter of `ObjectStore` on MinIO, through aioboto3 (E3.1b; DEP-11, SEC-10)."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterable, AsyncIterator
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

import aioboto3
from aiobotocore.config import AioConfig
from botocore.exceptions import ClientError

from kimoko.modules.storage.domain.keys import Bucket
from kimoko.modules.storage.domain.object_store import (
    ObjectExistsError,
    ObjectInfo,
    ObjectNotFoundError,
    UploadedPart,
)

if TYPE_CHECKING:
    from types_aiobotocore_s3.client import S3Client
    from types_aiobotocore_s3.type_defs import CompletedPartTypeDef

__all__ = ["S3ObjectStore"]

PART_SIZE: Final = 8 * 1024 * 1024  # S3 minimum is 5 MiB, except for the last part
_READ_CHUNK: Final = 1024 * 1024
_MISSING: Final = {"404", "NoSuchKey", "NotFound"}


class S3ObjectStore:
    """Buckets are named by configuration (one variable per bucket, DEPLOYMENT.md §8)."""

    def __init__(
        self,
        *,
        endpoint: str,
        presign_endpoint: str,
        buckets: dict[Bucket, str],
        access_key: str,
        secret_key: str,
    ) -> None:
        self._endpoint = endpoint
        self._presign_endpoint = presign_endpoint
        self._buckets = buckets
        self._session = aioboto3.Session(
            aws_access_key_id=access_key, aws_secret_access_key=secret_key, region_name="us-east-1"
        )
        self._config = AioConfig(s3={"addressing_style": "path"}, retries={"max_attempts": 3})

    def _client(self, endpoint: str | None = None) -> AbstractAsyncContextManager[S3Client]:
        return self._session.client(
            "s3", endpoint_url=endpoint or self._endpoint, config=self._config
        )

    async def put_stream(
        self,
        bucket: Bucket,
        key: str,
        chunks: AsyncIterable[bytes],
        *,
        content_type: str = "application/octet-stream",
        retain_until: datetime | None = None,
        overwrite: bool = False,
    ) -> int:
        extra: dict[str, Any] = {"ContentType": content_type}
        if not overwrite:
            extra["IfNoneMatch"] = "*"
        if retain_until is not None:
            extra["ObjectLockMode"] = "GOVERNANCE"
            extra["ObjectLockRetainUntilDate"] = retain_until
        name = self._buckets[bucket]
        async with self._client() as client:
            try:
                return await self._write(client, name, key, chunks, extra)
            except ClientError as error:
                if _code(error) in {"PreconditionFailed", "412"}:
                    raise ObjectExistsError(key) from None
                raise

    async def _write(
        self,
        client: S3Client,
        bucket: str,
        key: str,
        chunks: AsyncIterable[bytes],
        extra: dict[str, Any],
    ) -> int:
        total = 0
        buffer = bytearray()
        parts: list[CompletedPartTypeDef] = []
        upload_id: str | None = None
        try:
            async for chunk in chunks:
                buffer += chunk
                while len(buffer) >= PART_SIZE:
                    if upload_id is None:
                        upload_id = (
                            await client.create_multipart_upload(
                                Bucket=bucket, Key=key, **_mp(extra)
                            )
                        )["UploadId"]
                    body = bytes(buffer[:PART_SIZE])
                    del buffer[:PART_SIZE]
                    parts.append(await _part(client, bucket, key, upload_id, len(parts) + 1, body))
                    total += len(body)
            if upload_id is None:
                await client.put_object(Bucket=bucket, Key=key, Body=bytes(buffer), **extra)
                return len(buffer)
            if buffer:
                parts.append(
                    await _part(client, bucket, key, upload_id, len(parts) + 1, bytes(buffer))
                )
                total += len(buffer)
            done: dict[str, Any] = {}
            if "IfNoneMatch" in extra:
                done["IfNoneMatch"] = extra["IfNoneMatch"]
            await client.complete_multipart_upload(
                Bucket=bucket, Key=key, UploadId=upload_id, MultipartUpload={"Parts": parts}, **done
            )
            return total
        except BaseException:
            if upload_id is not None:
                with contextlib.suppress(Exception):
                    await client.abort_multipart_upload(Bucket=bucket, Key=key, UploadId=upload_id)
            raise

    async def get_stream(
        self, bucket: Bucket, key: str, *, start: int = 0, end: int | None = None
    ) -> AsyncIterator[bytes]:
        byte_range = f"bytes={start}-{'' if end is None else end}"
        async with self._client() as client:
            try:
                response = await client.get_object(
                    Bucket=self._buckets[bucket], Key=key, Range=byte_range
                )
            except ClientError as error:
                if _code(error) in _MISSING:
                    raise ObjectNotFoundError(key) from None
                raise
            body = response["Body"]
            try:
                while chunk := await body.read(_READ_CHUNK):
                    yield chunk
            finally:
                body.close()

    async def head(self, bucket: Bucket, key: str) -> ObjectInfo | None:
        async with self._client() as client:
            try:
                response = await client.head_object(Bucket=self._buckets[bucket], Key=key)
            except ClientError as error:
                if _code(error) in _MISSING:
                    return None
                raise
        return ObjectInfo(
            size_bytes=int(response["ContentLength"]),
            content_type=str(response.get("ContentType", "application/octet-stream")),
            retain_until=response.get("ObjectLockRetainUntilDate"),
        )

    async def copy(self, source: Bucket, key: str, target: Bucket, target_key: str) -> None:
        async with self._client() as client:
            await client.copy_object(
                Bucket=self._buckets[target],
                Key=target_key,
                CopySource={"Bucket": self._buckets[source], "Key": key},
            )

    async def set_retention(self, bucket: Bucket, key: str, until: datetime) -> None:
        async with self._client() as client:
            await client.put_object_retention(
                Bucket=self._buckets[bucket],
                Key=key,
                Retention={"Mode": "GOVERNANCE", "RetainUntilDate": until},
            )

    async def presign_get(
        self,
        bucket: Bucket,
        key: str,
        *,
        expires: timedelta = timedelta(seconds=60),
        filename: str | None = None,
        inline: bool = False,
        content_type: str | None = None,
    ) -> str:
        params: dict[str, Any] = {"Bucket": self._buckets[bucket], "Key": key}
        if filename is not None:
            kind = "inline" if inline else "attachment"
            params["ResponseContentDisposition"] = f'{kind}; filename="{_ascii(filename)}"'
        if content_type is not None:
            params["ResponseContentType"] = content_type
        async with self._client(self._presign_endpoint) as client:
            url: str = await client.generate_presigned_url(
                "get_object", Params=params, ExpiresIn=int(expires.total_seconds())
            )
        return url

    async def delete(self, bucket: Bucket, key: str) -> None:
        if bucket is Bucket.ARCHIVE:
            raise PermissionError("an archive object is never deleted (INV-1)")
        async with self._client() as client:
            await client.delete_object(Bucket=self._buckets[bucket], Key=key)

    async def create_multipart(
        self, bucket: Bucket, key: str, *, content_type: str = "application/octet-stream"
    ) -> str:
        async with self._client() as client:
            response = await client.create_multipart_upload(
                Bucket=self._buckets[bucket], Key=key, ContentType=content_type
            )
        return str(response["UploadId"])

    async def presign_part(
        self, bucket: Bucket, key: str, upload_id: str, part_number: int, *, expires: timedelta
    ) -> str:
        params = {
            "Bucket": self._buckets[bucket],
            "Key": key,
            "UploadId": upload_id,
            "PartNumber": part_number,
        }
        async with self._client(self._presign_endpoint) as client:
            url: str = await client.generate_presigned_url(
                "upload_part", Params=params, ExpiresIn=int(expires.total_seconds())
            )
        return url

    async def list_parts(self, bucket: Bucket, key: str, upload_id: str) -> list[UploadedPart]:
        parts: list[UploadedPart] = []
        marker = 0
        async with self._client() as client:
            while True:
                response = await client.list_parts(
                    Bucket=self._buckets[bucket],
                    Key=key,
                    UploadId=upload_id,
                    PartNumberMarker=marker,
                )
                parts += [
                    UploadedPart(int(p["PartNumber"]), str(p["ETag"]), int(p["Size"]))
                    for p in response.get("Parts", [])
                ]
                if not response.get("IsTruncated"):
                    return parts
                marker = int(response["NextPartNumberMarker"])

    async def complete_multipart(
        self, bucket: Bucket, key: str, upload_id: str, parts: list[UploadedPart]
    ) -> None:
        async with self._client() as client:
            await client.complete_multipart_upload(
                Bucket=self._buckets[bucket],
                Key=key,
                UploadId=upload_id,
                MultipartUpload={
                    "Parts": [{"ETag": p.etag, "PartNumber": p.part_number} for p in parts]
                },
            )

    async def abort_multipart(self, bucket: Bucket, key: str, upload_id: str) -> None:
        async with self._client() as client:
            await client.abort_multipart_upload(
                Bucket=self._buckets[bucket], Key=key, UploadId=upload_id
            )


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))


def _mp(extra: dict[str, Any]) -> dict[str, Any]:
    """Arguments `create_multipart_upload` accepts (no conditional write there)."""
    return {name: value for name, value in extra.items() if name != "IfNoneMatch"}


async def _part(
    client: S3Client, bucket: str, key: str, upload_id: str, number: int, body: bytes
) -> CompletedPartTypeDef:
    response = await client.upload_part(
        Bucket=bucket, Key=key, UploadId=upload_id, PartNumber=number, Body=body
    )
    return {"ETag": response["ETag"], "PartNumber": number}


def _ascii(filename: str) -> str:
    """Header-safe file name: no quote, backslash, control character or non-ASCII."""
    cleaned = "".join(c if 32 <= ord(c) < 127 and c not in '"\\' else "_" for c in filename)
    return cleaned or "file"
