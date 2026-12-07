"""Idempotent requests: `Idempotency-Key` (API_SPECIFICATION.md §5.1; ARCHITECTURE.md §8.1).

A request with `Idempotency-Key` goes through two steps:

1. before the endpoint, `IdempotencyStore.begin` looks the key up for the user: a stored
   response for the same request is replayed (`ReplayedResponse`, rendered by the handler
   installed with `install_idempotency`), a stored response for another request is
   `409 IDEMPOTENCY_KEY_REUSED`; an absent key where it is mandatory is
   `428 IDEMPOTENCY_KEY_REQUIRED`;
2. the service calls its commit hook **inside the transaction of the action**
   (`IdempotentResponse`): the response is rendered and stored there, so an action is never
   committed without its response, nor a response without its action. Two concurrent requests
   with the same key: the second `INSERT` waits for the first commit, finds the key, rolls its
   own action back and replays (or refuses) like step 1.

Only success responses are stored (an error rolls the action back): retrying after an error runs
the action again. "Same request" = same method, concrete path, active organisation and body
bytes (`request_hash`); the key is scoped by user, for 7 days, then purged daily
(`core.purge_idempotency_keys`, DATABASE_DESIGN.md §13.6).
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Final
from uuid import UUID

import procrastinate
import structlog
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import CursorResult, RowMapping, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.core.hashing import sha256_hex
from kimoko.core.i18n import translate
from kimoko.core.jobs import resources

IDEMPOTENCY_HEADER: Final = "Idempotency-Key"
RETENTION: Final = timedelta(days=7)
PURGE_BATCH: Final = 5000
# 8 to 128 visible ASCII characters (§5.1); the PWA sends a UUIDv7.
_KEY: Final = re.compile(r"^[\x21-\x7e]{8,128}$")
# Headers a replay must give back (`ETag`: the creation of an editable resource, E4.2); anything
# else is recomputed by the proxy or the application.
REPLAYED_HEADERS: Final = frozenset({"location", "etag"})

_log = structlog.get_logger(__name__)

_SELECT = text(
    "SELECT method_path, request_hash, response_status, response_body, response_headers"
    " FROM app.idempotency_key WHERE user_id = :user_id AND key = :key"
)
_INSERT = text(
    "INSERT INTO app.idempotency_key (user_id, key, organization_id, method_path, request_hash,"
    " response_status, response_body, response_headers, created_at)"
    " VALUES (:user_id, :key, :organization_id, :method_path, :request_hash, :status,"
    " CAST(:body AS jsonb), CAST(:headers AS jsonb), :created_at)"
    " ON CONFLICT (user_id, key) DO NOTHING RETURNING user_id"
)
_PURGE = text(
    "DELETE FROM app.idempotency_key WHERE ctid IN (SELECT ctid FROM app.idempotency_key"
    " WHERE created_at < :cutoff LIMIT :limit)"
)


@dataclass(frozen=True, slots=True)
class StoredResponse:
    status: int
    body: Any  # JSON value, as `jsonable_encoder` returns it
    headers: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not 200 <= self.status <= 299:
            raise ValueError("Only success responses are stored (API_SPECIFICATION.md §5.1)")
        unknown = {name.lower() for name in self.headers} - REPLAYED_HEADERS
        if unknown:
            raise ValueError(f"Headers not replayable: {sorted(unknown)}")

    def response(self) -> JSONResponse:
        return JSONResponse(self.body, status_code=self.status, headers=dict(self.headers))


class ReplayedResponse(Exception):
    """The request was already answered: the stored response is returned as is."""

    def __init__(self, stored: StoredResponse) -> None:
        super().__init__("idempotent replay")
        self.stored = stored


def key_reused() -> KimokoError:
    return KimokoError(ErrorCode.IDEMPOTENCY_KEY_REUSED)


def request_hash(method: str, path: str, organization_id: UUID | None, body: bytes) -> str:
    """Fingerprint of "the same request": method, concrete path, organisation, body bytes."""
    head = f"{method.upper()}\n{path}\n{organization_id or ''}\n".encode()
    return sha256_hex(head + body)


@dataclass(frozen=True, slots=True)
class IdempotentRequest:
    """A request that carries a fresh key: its response is stored by `record`."""

    user_id: UUID
    key: str
    organization_id: UUID | None
    method_path: str  # 'POST /audit:verify' : route template, as in DATABASE_DESIGN §13.3
    request_hash: str

    def outcome(self, row: RowMapping) -> ReplayedResponse | KimokoError:
        """Stored row for this key: replay if it answered this very request, 409 otherwise."""
        if row["method_path"] != self.method_path or row["request_hash"] != self.request_hash:
            return key_reused()
        return ReplayedResponse(
            StoredResponse(row["response_status"], row["response_body"], row["response_headers"])
        )

    async def record(self, uow: UnitOfWork, stored: StoredResponse) -> None:
        """Store `stored` in the transaction of the action (ARCHITECTURE.md §8.1).

        A concurrent request with the same key committed first: raise its outcome, which rolls
        this action back (`UnitOfWork`) and answers like a replay.
        """
        inserted = await uow.session.execute(
            _INSERT,
            {
                "user_id": self.user_id,
                "key": self.key,
                "organization_id": self.organization_id,
                "method_path": self.method_path,
                "request_hash": self.request_hash,
                "status": stored.status,
                "body": json.dumps(stored.body, ensure_ascii=False),
                "headers": json.dumps(dict(stored.headers)),
                "created_at": clock.now(),
            },
        )
        if inserted.first() is not None:
            return
        row = (await uow.session.execute(_SELECT, _key(self.user_id, self.key))).mappings().one()
        raise self.outcome(row)


class IdempotencyStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def begin(
        self, request: Request, user_id: UUID, organization_id: UUID | None, *, required: bool
    ) -> IdempotentRequest | None:
        """Step 1: `None` without key (allowed), else the request to record; raises a replay,
        `409 IDEMPOTENCY_KEY_REUSED`, `428 IDEMPOTENCY_KEY_REQUIRED` or `422` (bad format)."""
        key = request.headers.get(IDEMPOTENCY_HEADER)
        if key is None:
            if required:
                raise KimokoError(ErrorCode.IDEMPOTENCY_KEY_REQUIRED)
            return None
        if not _KEY.fullmatch(key):
            raise KimokoError(
                ErrorCode.VALIDATION_ERROR,
                field_errors=[
                    FieldError(IDEMPOTENCY_HEADER, "INVALID", translate("validation.INVALID"))
                ],
            )
        pending = IdempotentRequest(
            user_id=user_id,
            key=key,
            organization_id=organization_id,
            method_path=f"{request.method} {_route_path(request)}",
            request_hash=request_hash(
                request.method, request.url.path, organization_id, await request.body()
            ),
        )
        async with UnitOfWork(self._sessions, DbScope.for_user(user_id)) as uow:
            row = (await uow.session.execute(_SELECT, _key(user_id, key))).mappings().first()
        if row is not None:
            raise pending.outcome(row)
        return pending


class IdempotentResponse[T]:
    """Commit hook handed to a service: renders the response of `result` and, with a key,
    stores it in the transaction of the action. `response(result)` is what the endpoint
    returns, rendered once."""

    def __init__(
        self, pending: IdempotentRequest | None, render: Callable[[T], StoredResponse]
    ) -> None:
        self._pending = pending
        self._render = render
        self._rendered: StoredResponse | None = None

    async def __call__(self, uow: UnitOfWork, result: T) -> None:
        self._rendered = self._render(result)
        if self._pending is not None:
            await self._pending.record(uow, self._rendered)

    def response(self, result: T) -> JSONResponse:
        if self._rendered is None:
            self._rendered = self._render(result)
        return self._rendered.response()


type CommitHook[T] = Callable[[UnitOfWork, T], Awaitable[None]]


def render(status: int, body: object, headers: Mapping[str, str] | None = None) -> StoredResponse:
    """JSON form of a response model (`by_alias`, dates as ISO strings), as FastAPI sends it."""
    return StoredResponse(status, jsonable_encoder(body), dict(headers or {}))


async def _replayed(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ReplayedResponse)
    _log.info("idempotent_replay", path=_route_path(request))
    return exc.stored.response()


def install_idempotency(app: FastAPI) -> None:
    app.add_exception_handler(ReplayedResponse, _replayed)


class IdempotencyKeyPurger:
    """Deletes the keys older than `RETENTION`, by batches (DATABASE_DESIGN.md §13.6)."""

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], *, batch: int = PURGE_BATCH
    ) -> None:
        self._sessions = sessions
        self._batch = batch

    async def purge(self) -> int:
        cutoff = clock.now() - RETENTION
        total = 0
        while True:
            async with UnitOfWork(self._sessions, DbScope.for_platform()) as uow:
                result = await uow.session.execute(_PURGE, {"cutoff": cutoff, "limit": self._batch})
                assert isinstance(result, CursorResult)  # a DELETE
                deleted = result.rowcount
            total += deleted
            if deleted < self._batch:
                return total


def _key(user_id: UUID, key: str) -> dict[str, object]:
    return {"user_id": user_id, "key": key}


def _route_path(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) else request.url.path


blueprint = procrastinate.Blueprint()


@blueprint.periodic(cron="15 1 * * *")
@blueprint.task(name="core.purge_idempotency_keys", queue="default", pass_context=True)
async def purge_idempotency_keys(context: procrastinate.JobContext, timestamp: int) -> None:
    deleted = await IdempotencyKeyPurger(resources(context).sessions).purge()
    _log.info("idempotency_keys_purged", deleted=deleted)
