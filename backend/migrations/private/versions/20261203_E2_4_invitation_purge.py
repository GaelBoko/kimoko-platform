"""E2.4b purge of expired invitations: `DELETE` for `app_rw`, limited by a trigger (ADR 0016).

Revision ID: e2_4_private_invitation_purge
Revises: e2_3b_private_procrastinate
Create Date: 2026-12-03

DATABASE_DESIGN.md §3.2 (`invitation`: purge of expired ones in E2), DEPLOYMENT.md §19
(`identity.cleanup_invitations`, daily). ADR 0016 left `DELETE` out "until the purge comes with
its own right". The right comes with its limit: `trg_invitation_purge_only` refuses to delete an
accepted invitation (the history of an adhesion) or one still valid (message
`invitation_not_expired`). The purge runs under the RLS of each organisation (§4.5).
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e2_4_private_invitation_purge"
down_revision: str | Sequence[str] | None = "e2_3b_private_procrastinate"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE FUNCTION app.refuse_live_invitation_delete() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF OLD.status <> 'pending' OR OLD.expires_at >= statement_timestamp() THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'invitation_not_expired';
      END IF;
      RETURN OLD;
    END
    $$
    """,
    "CREATE TRIGGER trg_invitation_purge_only BEFORE DELETE ON app.invitation"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_live_invitation_delete()",
    "CREATE INDEX ix_invitation_expires_at ON app.invitation (expires_at) WHERE status = 'pending'",
    "GRANT DELETE ON app.invitation TO app_rw",
)

DOWNGRADE = (
    "REVOKE DELETE ON app.invitation FROM app_rw",
    "DROP INDEX app.ix_invitation_expires_at",
    "DROP TRIGGER trg_invitation_purge_only ON app.invitation",
    "DROP FUNCTION app.refuse_live_invitation_delete()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
