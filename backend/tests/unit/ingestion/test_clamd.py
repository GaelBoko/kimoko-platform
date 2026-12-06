"""The clamd `INSTREAM` client against a fake clamd (E3.4)."""

from __future__ import annotations

import asyncio
import struct
from collections.abc import AsyncIterator

import pytest

from kimoko.modules.ingestion.domain.antivirus import ScannerError
from kimoko.modules.ingestion.providers.clamd import ClamdScanner

EICAR = rb"X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


async def _fake_clamd(reply: bytes, received: list[bytes]) -> asyncio.Server:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        assert await reader.readexactly(10) == b"zINSTREAM\0"
        while (size := struct.unpack(">I", await reader.readexactly(4))[0]) != 0:
            received.append(await reader.readexactly(size))
        writer.write(reply)
        await writer.drain()
        writer.close()

    return await asyncio.start_server(handle, "127.0.0.1", 0)


async def _scan(reply: bytes, body: bytes = b"hello") -> tuple[object, bytes]:
    received: list[bytes] = []
    server = await _fake_clamd(reply, received)
    port = server.sockets[0].getsockname()[1]

    async def chunks() -> AsyncIterator[bytes]:
        yield body[:3]
        yield body[3:]

    try:
        return await ClamdScanner("127.0.0.1", port, timeout=5).scan(chunks()), b"".join(received)
    finally:
        server.close()


async def test_a_clean_file_is_clean_and_clamd_receives_every_byte():
    result, seen = await _scan(b"stream: OK\0", b"x" * 200_000)
    assert result.infected is False  # type: ignore[attr-defined]
    assert seen == b"x" * 200_000


async def test_eicar_is_reported_with_its_signature():
    result, _ = await _scan(b"stream: Eicar-Test-Signature FOUND\0", EICAR)
    assert (result.infected, result.signature) == (True, "Eicar-Test-Signature")  # type: ignore[attr-defined]


@pytest.mark.parametrize("reply", [b"INSTREAM size limit exceeded. ERROR\0", b"stream: x ERROR\0"])
async def test_an_error_is_never_a_verdict(reply: bytes):
    with pytest.raises(ScannerError):
        await _scan(reply)


async def test_an_unreachable_clamd_is_an_error():
    async def nothing() -> AsyncIterator[bytes]:
        yield b"x"

    with pytest.raises(ScannerError):
        await ClamdScanner("127.0.0.1", 1, timeout=2).scan(nothing())
