"""Body limit of the API (E4.4a; SEC-11): announced or streamed, a long body is `413`."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
from fastapi import FastAPI, Request

from kimoko.core.body_limit import BodyLimitMiddleware


def _client() -> httpx.AsyncClient:
    app = FastAPI()
    app.add_middleware(BodyLimitMiddleware, max_bytes=10)

    @app.post("/echo")
    async def echo(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _chunks(count: int) -> AsyncIterator[bytes]:
    for _ in range(count):
        yield b"abcd"


async def test_within_the_limit_reaches_the_application() -> None:
    async with _client() as client:
        assert (await client.post("/echo", content=b"x" * 10)).json() == {"size": 10}
        assert (await client.post("/echo", content=_chunks(2))).json() == {"size": 8}
        assert (await client.post("/echo")).json() == {"size": 0}


async def test_over_the_limit_is_413() -> None:
    async with _client() as client:
        for response in (
            await client.post("/echo", content=b"x" * 11),
            await client.post("/echo", content=_chunks(3)),  # no Content-Length
        ):
            assert response.status_code == 413
            assert response.headers["content-type"] == "application/problem+json"
            assert response.json()["code"] == "PAYLOAD_TOO_LARGE"
