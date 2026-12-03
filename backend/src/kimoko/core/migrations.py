"""Alembic environment shared by the two migration trees (DATABASE_DESIGN.md §20).

Each tree (`alembic -n private` / `-n public`) targets one database. The connection is the
`migrate` process configuration (`MigrateSettings`, role `app_owner`): its URL names a database,
which the tree replaces with its own, so a single secret serves both trees (ADR 0011).
Migrations are written in SQL with fully qualified names; there is no ORM metadata to compare.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Final

from alembic import command
from alembic.config import Config
from alembic.runtime.environment import EnvironmentContext
from sqlalchemy import Connection, pool
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine

from kimoko.core.config import ConfigurationError, MigrateSettings, load
from kimoko.core.db import database_url

TREE_DATABASES: Final[dict[str, str]] = {
    "private": "kimoko_private",
    "public": "kimoko_public",
}

# backend/alembic.ini, next to `src/`: the package is installed in editable mode, in the
# repository as in the image (backend/Dockerfile), so the file is found from this module.
ALEMBIC_INI: Final = Path(__file__).resolve().parents[3] / "alembic.ini"

TOUCH_UPDATED_AT_TRIGGER: Final = "trg_z_touch_updated_at"
"""DB-24: PostgreSQL fires same-moment triggers in name order. Immutability triggers are named
`trg_a_…` and run first; `updated_at` is touched last, only for rows they let through."""


def touch_updated_at_trigger(table: str) -> str:
    """SQL attaching `app.touch_updated_at()` to a private table that has `updated_at`."""
    return (
        f"CREATE TRIGGER {TOUCH_UPDATED_AT_TRIGGER} BEFORE UPDATE ON app.{table}"
        " FOR EACH ROW EXECUTE FUNCTION app.touch_updated_at()"
    )


_TABLE_NAME: Final = re.compile(r"^[a-z][a-z0-9_]*$")


def enable_tenant_rls(table: str) -> tuple[str, ...]:
    """SQL isolating a private table that carries `organization_id` (DATABASE_DESIGN.md §4.2).

    ENABLE and FORCE (the owner `app_owner` is subject to it too) and the policy
    `tenant_isolation` on every command, USING and WITH CHECK. `tests/security/
    test_rls_tenant_tables.py` checks this exact shape on every such table at head.
    Frozen: migrations replay this text, so a change needs a new function, never an edit.
    """
    if not _TABLE_NAME.fullmatch(table):
        raise ValueError(f"invalid table name: {table!r}")
    return (
        f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON app.{table}"
        " USING (organization_id = app.current_org())"
        " WITH CHECK (organization_id = app.current_org())",
    )


def tree_url(settings: MigrateSettings, tree: str) -> URL:
    """Connection URL of `app_owner` on the database of a migration tree."""
    try:
        database = TREE_DATABASES[tree]
    except KeyError:
        raise ConfigurationError(f"unknown migration tree: {tree}") from None
    url = database_url(settings.migration_database_url, settings.migration_database_password_file)
    return url.set(database=database)


def _configure_and_run(context: EnvironmentContext, connection: Connection) -> None:
    # One transaction per migration: a failing step leaves the previous ones applied and
    # recorded, never a half-applied migration.
    context.configure(connection=connection, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()


async def _run_online(context: EnvironmentContext, url: URL) -> None:
    engine = create_async_engine(
        url,
        poolclass=pool.NullPool,
        connect_args={"server_settings": {"application_name": "kimoko-migrate"}},
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(lambda sync: _configure_and_run(context, sync))
    finally:
        await engine.dispose()


def upgrade_all(config_path: Path = ALEMBIC_INI, revision: str = "head") -> list[str]:
    """`alembic -n <tree> upgrade <revision>` on every tree, private first (`kimoko migrate`).

    Runs synchronously: each tree's environment starts its own event loop. Returns the trees
    upgraded, in order; the first failure stops the run.
    """
    if not config_path.is_file():
        raise ConfigurationError(f"alembic configuration not found: {config_path}")
    done = []
    for tree in TREE_DATABASES:
        command.upgrade(Config(str(config_path), ini_section=tree), revision)
        done.append(tree)
    return done


def run_environment(context: EnvironmentContext) -> None:
    """Body of `migrations/<tree>/env.py`."""
    tree = context.config.config_ini_section
    settings = load(MigrateSettings)
    url = tree_url(settings, tree)
    if context.is_offline_mode():
        # SQL script for review (`alembic -n <tree> upgrade head --sql`): no password inside.
        context.configure(url=url.set(password=None), literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    asyncio.run(_run_online(context, url))
