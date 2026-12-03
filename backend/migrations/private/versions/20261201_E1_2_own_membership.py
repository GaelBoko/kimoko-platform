"""E1.2 personal scope: a user reads their own memberships without an active organization.

Revision ID: e1_2_private_own_membership
Revises: e1_1_private_identity
Create Date: 2026-12-01

H-25, ADR 0013 (proposed); DATABASE_DESIGN.md §4.4. `/me` and the choice of the active
organization need the memberships of a user in every organization, which `tenant_isolation`
hides. These permissive policies are SELECT only and apply only in the personal scope
(`app.user_scope = 'on'`, no `app.current_org_id`), so an organization transaction sees exactly
what it saw before and nothing can be written in the personal scope.
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e1_2_private_own_membership"
down_revision: str | Sequence[str] | None = "e1_1_private_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Fixed SQL, written out in full (no interpolation).
UPGRADE = (
    """
    CREATE POLICY own_membership ON app.membership FOR SELECT
      USING (app.current_org() IS NULL
             AND pg_catalog.current_setting('app.user_scope', true) = 'on'
             AND app.current_app_user() IS NOT NULL
             AND user_id = app.current_app_user())
    """,
    # The subquery reads app.membership under its own RLS, hence only the user's memberships.
    """
    CREATE POLICY own_membership ON app.membership_role FOR SELECT
      USING (app.current_org() IS NULL
             AND pg_catalog.current_setting('app.user_scope', true) = 'on'
             AND app.current_app_user() IS NOT NULL
             AND EXISTS (SELECT 1 FROM app.membership m
                         WHERE m.id = membership_role.membership_id
                           AND m.user_id = app.current_app_user()))
    """,
)

DOWNGRADE = (
    "DROP POLICY own_membership ON app.membership_role",
    "DROP POLICY own_membership ON app.membership",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
