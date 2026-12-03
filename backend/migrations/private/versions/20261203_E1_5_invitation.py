"""E1.5e invitations: an organisation invites an e-mail address with roles; the invited person
accepts from their own account (H-28, ADR 0016).

Revision ID: e1_5_private_invitation
Revises: e1_5_private_role_scope
Create Date: 2026-12-03

DATABASE_DESIGN.md §6. Tenant table: RLS ENABLE + FORCE + `tenant_isolation` (§4.2). The invited
person is not a member yet, so they read their own pending invitations in the personal scope
(H-25, ADR 0013) through the read-only policy `own_invitation`, matched on their Keycloak
subject. Acceptance writes in the organisation of the invitation. `roles` are checked by the
service at invitation time and by the foreign keys of `membership_role` at acceptance.
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e1_5_private_invitation"
down_revision: str | Sequence[str] | None = "e1_5_private_role_scope"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE app.invitation (
      id               uuid CONSTRAINT pk_invitation PRIMARY KEY,
      organization_id  uuid NOT NULL
                       CONSTRAINT fk_invitation_organization_id REFERENCES app.organization (id),
      email            text NOT NULL,
      -- Keycloak subject of the invited account (app_user.keycloak_sub once they sign in).
      subject          text NOT NULL,
      roles            text[] NOT NULL,
      status           text NOT NULL DEFAULT 'pending',
      invited_by       uuid CONSTRAINT fk_invitation_invited_by REFERENCES app.app_user (id),
      created_at       timestamptz NOT NULL DEFAULT now(),
      updated_at       timestamptz NOT NULL DEFAULT now(),
      expires_at       timestamptz NOT NULL,
      accepted_at      timestamptz,
      accepted_by      uuid CONSTRAINT fk_invitation_accepted_by REFERENCES app.app_user (id),
      CONSTRAINT ck_invitation_email CHECK (email = lower(email) AND email LIKE '_%@_%'),
      CONSTRAINT ck_invitation_subject CHECK (subject <> ''),
      CONSTRAINT ck_invitation_roles CHECK (cardinality(roles) <= 16),
      CONSTRAINT ck_invitation_status CHECK (status IN ('pending', 'accepted')),
      CONSTRAINT ck_invitation_accepted CHECK (
        (status = 'accepted') = (accepted_at IS NOT NULL AND accepted_by IS NOT NULL)),
      CONSTRAINT ck_invitation_expires_at CHECK (expires_at > created_at)
    )
    """,
    # One pending invitation per address and organisation: inviting again updates it.
    "CREATE UNIQUE INDEX uq_invitation_pending_email ON app.invitation (organization_id, email)"
    " WHERE status = 'pending'",
    "CREATE INDEX ix_invitation_subject ON app.invitation (subject) WHERE status = 'pending'",
    "CREATE INDEX ix_invitation_invited_by ON app.invitation (invited_by)",
    "CREATE INDEX ix_invitation_accepted_by ON app.invitation (accepted_by)",
    "CREATE TRIGGER trg_z_touch_updated_at BEFORE UPDATE ON app.invitation"
    " FOR EACH ROW EXECUTE FUNCTION app.touch_updated_at()",
    "ALTER TABLE app.invitation ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.invitation FORCE ROW LEVEL SECURITY",
    "CREATE POLICY tenant_isolation ON app.invitation"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    """
    CREATE POLICY own_invitation ON app.invitation FOR SELECT
      USING (app.current_org() IS NULL
             AND pg_catalog.current_setting('app.user_scope', true) = 'on'
             AND app.current_app_user() IS NOT NULL
             AND EXISTS (SELECT 1 FROM app.app_user u
                         WHERE u.id = app.current_app_user()
                           AND u.keycloak_sub = invitation.subject))
    """,
    # No DELETE: an expired invitation is purged by `identity.cleanup_invitations` (E2).
    "REVOKE ALL ON app.invitation FROM PUBLIC",
    "GRANT SELECT, INSERT, UPDATE ON app.invitation TO app_rw",
)

DOWNGRADE = ("DROP TABLE app.invitation",)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
