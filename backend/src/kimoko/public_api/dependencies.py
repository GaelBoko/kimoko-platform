"""What the entry point (`main_public_api.py`) hands to the routers through `app.state`.

`public_api` imports, from `kimoko`, only `core.config`, `core.errors`, `core.ids` and
`core.clock` (`public-api-subset`): the database sessions and the cursor signer are built by the
entry point and reached here through these dependencies and protocols.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import AsyncIterator, Sequence
from typing import Protocol

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.errors import ErrorCode, KimokoError

__all__ = ["CursorSigner", "cursor_scope", "cursor_signer", "public_session"]

type CursorValue = str | int | None


class CursorSigner(Protocol):
    """Opaque, signed, expiring cursors (`core.pagination.CursorCodec` behind it)."""

    def encode(self, scope: str, after: Sequence[CursorValue]) -> str: ...

    def decode(self, cursor: str, scope: str) -> tuple[CursorValue, ...]: ...


def cursor_scope(endpoint: str, **parameters: CursorValue) -> str:
    """Binds a cursor to its endpoint, sort and filters (no raw value kept)."""
    canonical = json.dumps([endpoint, parameters], separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def cursor_signer(request: Request) -> CursorSigner:
    signer = getattr(request.app.state, "public_cursors", None)
    if signer is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return signer  # type: ignore[no-any-return]  # set by main_public_api.build_app


async def public_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One read-only transaction of `kimoko_public` per request (`public_reader`)."""
    sessions: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "public_sessions", None
    )
    if sessions is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    async with sessions.begin() as session:
        await session.execute(text("SET TRANSACTION READ ONLY"))
        yield session
