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
from urllib.parse import urlsplit

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.public_api.bucket import PublicReaderBucket
from kimoko.public_api.report_challenge import ReportChallenges

PREFIX = "/public/v1"

__all__ = [
    "PREFIX",
    "CursorSigner",
    "PublicLinks",
    "cursor_scope",
    "cursor_signer",
    "public_bucket",
    "public_links",
    "public_session",
    "report_challenges",
    "report_session",
]

type CursorValue = str | int | None


class CursorSigner(Protocol):
    """Opaque, signed, expiring cursors (`core.pagination.CursorCodec` behind it)."""

    def encode(self, scope: str, after: Sequence[CursorValue]) -> str: ...

    def decode(self, cursor: str, scope: str) -> tuple[CursorValue, ...]: ...


class PublicLinks:
    """The links a public response carries: API paths and the portal's permalinks."""

    def __init__(self, portal_url: str) -> None:
        self._portal = portal_url.rstrip("/")
        parts = urlsplit(self._portal)
        self.origin = f"{parts.scheme}://{parts.netloc}"  # the only origin of a report (API-18)

    def permalink(self, org: str, slug: str, number: int) -> str:
        return f"{self._portal}/p/{org}/{slug}/{number}"

    @staticmethod
    def page(org: str, slug: str, number: int) -> str:
        return f"{PREFIX}/publications/{org}/{slug}/pages/{number}"


def public_links(request: Request) -> PublicLinks:
    links = getattr(request.app.state, "public_links", None)
    if not isinstance(links, PublicLinks):
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return links


def public_bucket(request: Request) -> PublicReaderBucket:
    bucket = getattr(request.app.state, "public_bucket", None)
    if not isinstance(bucket, PublicReaderBucket):
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return bucket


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


async def report_session(request: Request) -> AsyncIterator[AsyncSession]:
    """The one writing transaction of the public API: a report into `pub.incoming_report`, the
    only table `public_reader` may insert into, and never read back (ARCH-07, E12.2a)."""
    sessions: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "public_sessions", None
    )
    if sessions is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    async with sessions.begin() as session:
        yield session


def report_challenges(request: Request) -> ReportChallenges:
    challenges = getattr(request.app.state, "report_challenges", None)
    if not isinstance(challenges, ReportChallenges):
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return challenges
