"""A stored file read in clear at any position (E13.4b, ADR 0093): the check of an export needs the
directory at the end of the ZIP, then its entries, and nothing may be written in clear on a disk.

Synchronous, for a library run in a thread (`zipfile`): the bytes come from the store through the
event loop. Only one window of segments is held in memory, each segment authenticated.
"""

from __future__ import annotations

import asyncio
import io
from typing import Final

from kimoko.modules.storage.domain.envelope import (
    HEADER_BYTES,
    SEGMENT_BYTES,
    TAG_BYTES,
    decrypt_segments,
    encrypted_size,
)
from kimoko.modules.storage.domain.keys import Bucket, object_context
from kimoko.modules.storage.domain.object_store import ObjectStore

__all__ = ["EncryptedReader"]

_WINDOW_SEGMENTS: Final = 64  # 4 MiB
_FULL: Final = SEGMENT_BYTES + TAG_BYTES
_FETCH_TIMEOUT_SECONDS: Final = 120


class EncryptedReader(io.RawIOBase):
    """`size` is the clear size. Never call it from the thread of `loop`: it would wait for
    itself."""

    def __init__(
        self,
        store: ObjectStore,
        dek: bytes,
        bucket: Bucket,
        key: str,
        size: int,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        super().__init__()
        self._store, self._dek, self._bucket, self._key = store, dek, bucket, key
        self._size, self._loop, self._position = size, loop, 0
        self._header = b""
        self._window, self._window_start = b"", 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._position

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self._position, io.SEEK_END: self._size}[whence]
        if base + offset < 0:
            raise ValueError("negative seek position")
        self._position = base + offset
        return self._position

    def readinto(self, buffer: memoryview) -> int:  # type: ignore[override]  # any buffer
        if self._position >= self._size:
            return 0
        start = self._position - self._window_start
        if not 0 <= start < len(self._window):
            self._load(self._position // SEGMENT_BYTES)
            start = self._position - self._window_start
        chunk = self._window[start : start + len(buffer)]
        buffer[: len(chunk)] = chunk
        self._position += len(chunk)
        return len(chunk)

    def _load(self, first: int) -> None:
        if not self._header:
            self._header = self._fetch(0, HEADER_BYTES)
        end = encrypted_size(self._size)
        start = HEADER_BYTES + first * _FULL
        stop = min(start + _WINDOW_SEGMENTS * _FULL, end)
        self._window = decrypt_segments(
            self._dek,
            self._header,
            self._fetch(start, stop),
            first=first,
            final=stop == end,
            context=object_context(self._bucket, self._key),
        )
        self._window_start = first * SEGMENT_BYTES

    def _fetch(self, start: int, stop: int) -> bytes:
        async def fetch() -> bytes:
            chunks = self._store.get_stream(self._bucket, self._key, start=start, end=stop - 1)
            return b"".join([chunk async for chunk in chunks])

        future = asyncio.run_coroutine_threadsafe(fetch(), self._loop)
        return future.result(_FETCH_TIMEOUT_SECONDS)
