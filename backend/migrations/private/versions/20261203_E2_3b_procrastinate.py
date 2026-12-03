"""E2.3b Procrastinate job queue in the schema `procrastinate` (ARCHITECTURE.md §9.2, §10).

Revision ID: e2_3b_private_procrastinate
Revises: e2_3_private_outbox
Create Date: 2026-12-03

The schema `procrastinate` (created empty, owned by `app_owner`, E0.6) receives the tables,
types, functions and triggers of Procrastinate 3.12.0, from a copy kept next to the migrations
(`sql/procrastinate-3.12.0-schema.sql`): a migration never depends on the installed library.
`tests/unit/core/test_jobs.py` fails when the library and the copy diverge, so that an upgrade
of Procrastinate comes with a migration applying its own migration files.

- Objects are created with `search_path = procrastinate`, the way Procrastinate expects them;
  every function then gets `SET search_path = procrastinate, pg_catalog`, so that the
  dispatcher can defer jobs from an `app_rw` session whose search path does not include the
  schema (`core.dispatcher`, same transaction as `dispatched_at`).
- `app_rw` (the workers) reads and writes the tables and runs the functions; nothing is granted
  to PUBLIC. No RLS: jobs carry identifiers only (DB-03 applies to them as to the outbox).

Downgrade: the schema is emptied (jobs are lost) and recreated as E0.6 left it.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from alembic import op
from sqlalchemy.util import await_only

revision: str = "e2_3b_private_procrastinate"
down_revision: str | Sequence[str] | None = "e2_3_private_outbox"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA_SQL = Path(__file__).parent.parent / "sql" / "procrastinate-3.12.0-schema.sql"

AFTER_SCHEMA = (
    """
    DO $$
    DECLARE fn regprocedure;
    BEGIN
      FOR fn IN SELECT p.oid::regprocedure FROM pg_proc p
                WHERE p.pronamespace = 'procrastinate'::regnamespace LOOP
        EXECUTE format('ALTER FUNCTION %s SET search_path = procrastinate, pg_catalog', fn);
      END LOOP;
    END
    $$
    """,
    "REVOKE ALL ON ALL TABLES IN SCHEMA procrastinate FROM PUBLIC",
    "REVOKE ALL ON ALL SEQUENCES IN SCHEMA procrastinate FROM PUBLIC",
    "REVOKE ALL ON ALL FUNCTIONS IN SCHEMA procrastinate FROM PUBLIC",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA procrastinate TO app_rw",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA procrastinate TO app_rw",
    "GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA procrastinate TO app_rw",
)

DOWNGRADE = (
    "DROP SCHEMA procrastinate CASCADE",
    "CREATE SCHEMA procrastinate AUTHORIZATION app_owner",
    "REVOKE ALL ON SCHEMA procrastinate FROM PUBLIC",
    "GRANT USAGE ON SCHEMA procrastinate TO app_rw",
)


def upgrade() -> None:
    op.execute("SET LOCAL search_path TO procrastinate")
    # Several statements with dollar-quoted bodies: asyncpg runs them in one simple-protocol
    # call, on the connection (and in the transaction) of the migration.
    driver = op.get_bind().connection.driver_connection
    await_only(driver.execute(SCHEMA_SQL.read_text(encoding="utf-8")))
    op.execute("SET LOCAL search_path TO pg_catalog, public")
    for statement in AFTER_SCHEMA:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
