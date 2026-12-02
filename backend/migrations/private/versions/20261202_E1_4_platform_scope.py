"""E1.4 platform scope: no organisation is ever active in the platform context.

Revision ID: e1_4_private_platform_scope
Revises: e1_2_private_own_membership
Create Date: 2026-12-02

DB-04, DATABASE_DESIGN.md §4.2, §4.4. Platform operations run with `app.platform_scope = 'on'`
and without `app.current_org_id`, so they see no content table. `DbScope` already forbids both
together; from now on the database also ignores an organisation set in the platform context:
`app.current_org()` is NULL there, so every `tenant_isolation` policy is false (INV-5, second
level). Still a plain SQL function without SET clause, so the planner can inline it.
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e1_4_private_platform_scope"
down_revision: str | Sequence[str] | None = "e1_2_private_own_membership"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# CREATE OR REPLACE keeps the grants of E0.6 (EXECUTE to app_rw only) and the policies that
# reference the function.
UPGRADE = (
    """
    CREATE OR REPLACE FUNCTION app.current_org() RETURNS uuid
      LANGUAGE sql STABLE PARALLEL SAFE SECURITY INVOKER
      AS $$ SELECT CASE
                     WHEN pg_catalog.current_setting('app.platform_scope', true) = 'on' THEN NULL
                     ELSE NULLIF(pg_catalog.current_setting('app.current_org_id', true), '')::uuid
                   END $$
    """,
)

# Definition of E0.6.
DOWNGRADE = (
    """
    CREATE OR REPLACE FUNCTION app.current_org() RETURNS uuid
      LANGUAGE sql STABLE PARALLEL SAFE SECURITY INVOKER
      AS $$ SELECT NULLIF(pg_catalog.current_setting('app.current_org_id', true), '')::uuid $$
    """,
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
