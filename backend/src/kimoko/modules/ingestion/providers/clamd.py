"""clamd over TCP, `INSTREAM` (E3.4; DEP-05). The scan sees clear text, streamed: nothing is
written to disk. Replies: `stream: OK`, `stream: <name> FOUND`, `... ERROR`."""

from __future__ import annotations

import asyncio
import contextlib
import struct
from collections.abc import AsyncIterable

from kimoko.modules.ingestion.domain.antivirus import ScannerError, ScanResult

__all__ = ["ClamdScanner"]

_CHUNK = 64 * 1024


class ClamdScanner:
    def __init__(self, host: str, port: int, *, timeout: float = 600.0) -> None:
        self._host = host
        self._port = port
        self._timeout = timeout

    async def scan(self, chunks: AsyncIterable[bytes]) -> ScanResult:
        try:
            async with asyncio.timeout(self._timeout):
                return await self._scan(chunks)
        except (OSError, TimeoutError, asyncio.IncompleteReadError) as error:
            raise ScannerError(f"clamd unreachable or too slow: {type(error).__name__}") from error

    async def _scan(self, chunks: AsyncIterable[bytes]) -> ScanResult:
        reader, writer = await asyncio.open_connection(self._host, self._port)
        try:
            writer.write(b"zINSTREAM\0")
            async for chunk in chunks:
                for start in range(0, len(chunk), _CHUNK):
                    part = chunk[start : start + _CHUNK]
                    writer.write(struct.pack(">I", len(part)) + part)
                    await writer.drain()
            writer.write(struct.pack(">I", 0))
            await writer.drain()
            reply = (await reader.readuntil(b"\0")).rstrip(b"\0").decode("utf-8", "replace")
        finally:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()
        return _parse(reply)


def _parse(reply: str) -> ScanResult:
    text = reply.removeprefix("stream:").strip()
    if text == "OK":
        return ScanResult(infected=False)
    if text.endswith(" FOUND"):
        return ScanResult(infected=True, signature=text.removesuffix(" FOUND"))
    raise ScannerError(f"clamd answered: {text[:80]}")
