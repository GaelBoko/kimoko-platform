"""Database access: async engines and the `UnitOfWork`.

References: ARCHITECTURE.md §7, §8; DATABASE_DESIGN.md §4.

One business transaction = one `UnitOfWork`. On entry it sets, **transaction-locally**, the
variables read by the RLS policies (`app.current_org()`, `app.current_user_id`, DB-04
`app.platform_scope`, H-25 `app.user_scope`); they disappear at COMMIT or ROLLBACK, so a pooled
connection never carries the scope of a previous transaction. Audit entries, outbox events and
idempotent responses are written through the same session, hence in the same transaction (INV-6).

The scope is built from the `TenantContext` (E1.3); this module only knows identifiers.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import TracebackType
from typing import Self
from uuid import UUID

import structlog
from pydantic import SecretStr
from sqlalchemy import URL, make_url, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    AsyncSessionTransaction,
    async_sessionmaker,
    create_async_engine,
)

from kimoko.core.errors import translate_database_error

_log = structlog.get_logger("kimoko.db")

_SET_SCOPE = text(
    "SELECT set_config('app.current_org_id', :org, true),"
    " set_config('app.current_user_id', :user, true),"
    " set_config('app.platform_scope', :platform, true),"
    " set_config('app.user_scope', :personal, true)"
)


@dataclass(frozen=True, slots=True)
class DbScope:
    """Who the transaction acts for. Exactly one of: an organisation, the platform (DB-04), or
    a user without organisation (H-25).

    The personal scope sees the global tables and, with a user, only that user's own memberships
    (policy `own_membership`, read-only); without a user it sees the global tables only, which is
    what authentication needs before the user is known (E1.2).
    """

    organization_id: UUID | None
    user_id: UUID | None  # None for a named system actor (e.g. `system:publisher`)
    platform: bool = False
    personal: bool = False

    def __post_init__(self) -> None:
        if self.platform and self.personal:
            raise ValueError("A scope is either the platform or a user, not both (DB-04, H-25)")
        if self.platform and self.organization_id is not None:
            raise ValueError("A platform scope never carries an organisation (DB-04)")
        if self.personal and self.organization_id is not None:
            raise ValueError("A personal scope never carries an organisation (H-25)")
        if not (self.platform or self.personal) and self.organization_id is None:
            raise ValueError("A transaction needs an organisation or the platform scope (INV-5)")

    @classmethod
    def for_organization(cls, organization_id: UUID, user_id: UUID | None = None) -> Self:
        return cls(organization_id=organization_id, user_id=user_id)

    @classmethod
    def for_platform(cls, user_id: UUID | None = None) -> Self:
        return cls(organization_id=None, user_id=user_id, platform=True)

    @classmethod
    def for_user(cls, user_id: UUID | None) -> Self:
        """No organisation: global tables, plus the user's own memberships (H-25, ADR 0013)."""
        return cls(organization_id=None, user_id=user_id, personal=True)


def database_url(url: str, password: SecretStr) -> URL:
    """Connection URL with the password from its secret file, on the asyncpg driver."""
    parsed = make_url(url)
    if parsed.get_backend_name() != "postgresql":
        raise ValueError("Kimoko databases are PostgreSQL")
    return parsed.set(drivername="postgresql+asyncpg", password=password.get_secret_value())


def create_engine(
    url: str, password: SecretStr, *, application_name: str, pool_size: int = 10
) -> AsyncEngine:
    return create_async_engine(
        database_url(url, password),
        pool_size=pool_size,
        pool_pre_ping=True,
        hide_parameters=True,  # SQL parameters may contain content (SEC-06)
        connect_args={"server_settings": {"application_name": application_name}},
    )


def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


def _postgres_error(exc: DBAPIError) -> tuple[str | None, str | None]:
    """SQLSTATE and server message of the driver error behind a SQLAlchemy exception."""
    # The asyncpg exception (cause of the SQLAlchemy adapter error) carries both attributes.
    sqlstate: str | None = None
    message: str | None = None
    for candidate in (exc.orig, getattr(exc.orig, "__cause__", None)):
        value = getattr(candidate, "sqlstate", None)
        if sqlstate is None and isinstance(value, str):
            sqlstate = value
        value = getattr(candidate, "message", None)
        if message is None and isinstance(value, str):
            message = value
    return sqlstate, message


class UnitOfWork:
    """`async with UnitOfWork(sessions, scope) as uow:` — commit on success, rollback otherwise.

    Database errors raised by triggers are translated into business errors (`core.errors`);
    an unknown database error becomes `INTERNAL_ERROR` and is logged as an alert, with its
    SQLSTATE only.
    """

    def __init__(self, sessions: async_sessionmaker[AsyncSession], scope: DbScope) -> None:
        self._sessions = sessions
        self.scope = scope
        self._session: AsyncSession | None = None
        self._transaction: AsyncSessionTransaction | None = None

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("UnitOfWork used outside its `async with` block")
        return self._session

    async def __aenter__(self) -> Self:
        session = self._sessions()
        try:
            self._transaction = await session.begin()
            await session.execute(
                _SET_SCOPE,
                {
                    "org": str(self.scope.organization_id or ""),
                    "user": str(self.scope.user_id or ""),
                    "platform": "on" if self.scope.platform else "",
                    "personal": "on" if self.scope.personal else "",
                },
            )
        except BaseException:
            await session.close()
            raise
        self._session = session
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        session, transaction = self.session, self._transaction
        assert transaction is not None
        try:
            if exc is None:
                try:
                    await transaction.commit()
                except DBAPIError as commit_error:  # deferred constraint triggers (INV-7)
                    raise self._translate(commit_error) from commit_error
            else:
                await transaction.rollback()
                if isinstance(exc, DBAPIError):
                    raise self._translate(exc) from exc
        finally:
            await session.close()
            self._session = None
            self._transaction = None

    @staticmethod
    def _translate(exc: DBAPIError) -> Exception:
        sqlstate, message = _postgres_error(exc)
        translation = translate_database_error(sqlstate, message)
        if not translation.known:
            _log.error("database_error_unmapped", sqlstate=sqlstate)
        return translation.error
