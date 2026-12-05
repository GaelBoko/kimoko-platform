"""Port of the object store (ARCHITECTURE.md §20: `ObjectStore`, adapter `S3ObjectStore`)."""

from __future__ import annotations

from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from kimoko.modules.storage.domain.keys import Bucket

__all__ = [
    "ObjectExistsError",
    "ObjectInfo",
    "ObjectNotFoundError",
    "ObjectStore",
    "UploadedPart",
]


class ObjectExistsError(Exception):
    """A write-once object already exists under this key (content-addressed: same content)."""


class ObjectNotFoundError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class ObjectInfo:
    size_bytes: int
    content_type: str
    retain_until: datetime | None = None


@dataclass(frozen=True, slots=True)
class UploadedPart:
    part_number: int
    etag: str
    size_bytes: int


class ObjectStore(Protocol):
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
        """Write the object (multipart beyond one part); returns the size written.

        Without `overwrite`, an existing key raises `ObjectExistsError` and is left untouched.
        `retain_until` sets a GOVERNANCE retention (Object Lock, DEP-11).
        """
        ...

    def get_stream(
        self, bucket: Bucket, key: str, *, start: int = 0, end: int | None = None
    ) -> AsyncIterator[bytes]:
        """Bytes `[start, end]` (inclusive, HTTP semantics) of the object."""
        ...

    async def head(self, bucket: Bucket, key: str) -> ObjectInfo | None: ...

    async def copy(self, source: Bucket, key: str, target: Bucket, target_key: str) -> None: ...

    async def set_retention(self, bucket: Bucket, key: str, until: datetime) -> None: ...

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
        """Short-lived download URL on the public (browser-facing) endpoint (SEC-10)."""
        ...

    async def delete(self, bucket: Bucket, key: str) -> None:
        """Delete from `working` or `derivatives`; the archive never loses an object (INV-1)."""
        ...

    # --- Multipart upload straight from the browser (E3.3b; API-09) ---------------------------

    async def create_multipart(
        self, bucket: Bucket, key: str, *, content_type: str = "application/octet-stream"
    ) -> str:
        """Start a multipart upload; returns its store identifier."""
        ...

    async def presign_part(
        self,
        bucket: Bucket,
        key: str,
        upload_id: str,
        part_number: int,
        *,
        expires: timedelta,
    ) -> str:
        """URL the browser `PUT`s one part to (browser-facing endpoint)."""
        ...

    async def list_parts(self, bucket: Bucket, key: str, upload_id: str) -> list[UploadedPart]:
        """Parts the store really holds, by number (what the browser claims is not trusted)."""
        ...

    async def complete_multipart(
        self, bucket: Bucket, key: str, upload_id: str, parts: list[UploadedPart]
    ) -> None: ...

    async def abort_multipart(self, bucket: Bucket, key: str, upload_id: str) -> None: ...
