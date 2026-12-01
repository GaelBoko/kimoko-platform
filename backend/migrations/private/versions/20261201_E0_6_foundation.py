"""E0.6 foundation of kimoko_private: extensions, schemas, French search, tenant helpers.

Revision ID: e0_6_private_foundation
Revises:
Create Date: 2026-12-01

DATABASE_DESIGN.md §1, §4.2, §14 (DB-24, DB-25), §17, §23 (E0). Roles and databases come from
infra/postgres/init (ADR 0010). No table yet: E1 creates the first ones.
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e0_6_private_foundation"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Trusted extensions (PostgreSQL >= 13): the database owner app_owner may create them without
# superuser rights. They live in the `public` schema, where PUBLIC keeps USAGE but not CREATE.
EXTENSIONS = ("pgcrypto", "unaccent", "pg_trgm", "btree_gist")

UPGRADE = (
    *(f"CREATE EXTENSION {name} WITH SCHEMA public" for name in EXTENSIONS),
    # Schemas owned by app_owner; app_rw only uses them. Table rights are granted table by
    # table by the migration that creates each table (§3.2): no default privileges here.
    "CREATE SCHEMA app AUTHORIZATION app_owner",
    "CREATE SCHEMA procrastinate AUTHORIZATION app_owner",
    "REVOKE ALL ON SCHEMA app, procrastinate FROM PUBLIC",
    "GRANT USAGE ON SCHEMA app, procrastinate TO app_rw",
    # French full-text search, accent-insensitive (§17).
    "CREATE TEXT SEARCH CONFIGURATION app.french_unaccent (COPY = pg_catalog.french)",
    "ALTER TEXT SEARCH CONFIGURATION app.french_unaccent"
    " ALTER MAPPING FOR hword, hword_part, word WITH public.unaccent, pg_catalog.french_stem",
    # Tenant of the current transaction, set by UnitOfWork with SET LOCAL (§4.2, INV-5).
    # NULL when unset: every tenant_isolation policy is then false and no row is visible.
    # Plain SQL functions without SET clause so that the planner can inline them in policies;
    # pg_catalog is qualified so that search_path cannot redirect the call.
    """
    CREATE FUNCTION app.current_org() RETURNS uuid
      LANGUAGE sql STABLE PARALLEL SAFE SECURITY INVOKER
      AS $$ SELECT NULLIF(pg_catalog.current_setting('app.current_org_id', true), '')::uuid $$
    """,
    """
    CREATE FUNCTION app.current_app_user() RETURNS uuid
      LANGUAGE sql STABLE PARALLEL SAFE SECURITY INVOKER
      AS $$ SELECT NULLIF(pg_catalog.current_setting('app.current_user_id', true), '')::uuid $$
    """,
    "REVOKE ALL ON FUNCTION app.current_org(), app.current_app_user() FROM PUBLIC",
    "GRANT EXECUTE ON FUNCTION app.current_org(), app.current_app_user() TO app_rw",
    # Shared trigger function, attached per table as trg_z_touch_updated_at (DB-24): the
    # `z` makes it fire after the immutability triggers (`trg_a_…`) of the same moment.
    # Firing a trigger needs no EXECUTE right, so none is granted (DB-25: SECURITY INVOKER).
    """
    CREATE FUNCTION app.touch_updated_at() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog
      AS $$ BEGIN NEW.updated_at := now(); RETURN NEW; END $$
    """,
    "REVOKE ALL ON FUNCTION app.touch_updated_at() FROM PUBLIC",
    "COMMENT ON FUNCTION app.touch_updated_at() IS"
    " 'BEFORE UPDATE FOR EACH ROW, trigger name trg_z_touch_updated_at (DB-24)'",
)

DOWNGRADE = (
    "DROP FUNCTION app.touch_updated_at()",
    "DROP FUNCTION app.current_app_user()",
    "DROP FUNCTION app.current_org()",
    "DROP TEXT SEARCH CONFIGURATION app.french_unaccent",
    # RESTRICT (default): fails if a later migration left an object behind.
    "DROP SCHEMA procrastinate",
    "DROP SCHEMA app",
    *(f"DROP EXTENSION {name}" for name in reversed(EXTENSIONS)),
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
