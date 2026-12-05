"""E2.6 in-app notifications: `notification` (DB-20).

Revision ID: e2_6_private_notification
Revises: e2_5_private_idempotency_key
Create Date: 2026-12-04

DATABASE_DESIGN.md §13.5. A notification tells one member of an organisation that something
needs them (H-03 "the author is notified", imports, withdrawals). It holds identifiers and i18n
parameters only, never content (SECURITY_MODEL.md §8: never content of a resource the addressee
cannot read).

Rights, on top of `tenant_isolation`:
- RESTRICTIVE policies `notification_recipient` (SELECT) and `notification_recipient_update`
  (UPDATE): a user only sees and marks read their own notifications; a transaction without
  user (a worker, `system:*`) sees those of its organisation (sending the e-mails, E2.6b; the
  purge). Inserting stays open in the organisation: a producer notifies someone else.
- UPDATE granted on `read_at` only, and `trg_notification_read_once` refuses to unset or change
  it: a notification is read once.
- DELETE only by the purge: `trg_notification_purge_only` refuses unread notifications and
  those read less than 180 days ago (§13.6).

Added to the reference DDL: named constraints, `fk_notification_user_id`, `ck_notification_params`
(JSON object), `ix_notification_user_created` (the list, read or not) and `ix_notification_read_at`
(the purge).
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e2_6_private_notification"
down_revision: str | Sequence[str] | None = "e2_5_private_idempotency_key"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RECIPIENT = "(user_id = app.current_app_user() OR app.current_app_user() IS NULL)"

UPGRADE = (
    """
    CREATE TABLE app.notification (
      id               uuid PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_notification_organization_id
                         REFERENCES app.organization (id),
      user_id          uuid NOT NULL CONSTRAINT fk_notification_user_id
                         REFERENCES app.app_user (id),
      kind             text NOT NULL,
      object_type      text NOT NULL,
      object_id        uuid NOT NULL,
      params           jsonb NOT NULL DEFAULT '{}'::jsonb,
      created_at       timestamptz NOT NULL DEFAULT now(),
      read_at          timestamptz,
      CONSTRAINT ck_notification_kind CHECK (kind ~ '^[a-z][a-z0-9_]{0,62}$'),
      CONSTRAINT ck_notification_object_type CHECK (object_type ~ '^[a-z][a-z0-9_]{0,62}$'),
      CONSTRAINT ck_notification_params CHECK (jsonb_typeof(params) = 'object'),
      CONSTRAINT ck_notification_read_at CHECK (read_at IS NULL OR read_at >= created_at)
    )
    """,
    "CREATE INDEX ix_notification_user_unread ON app.notification"
    " (organization_id, user_id, created_at) WHERE read_at IS NULL",
    "CREATE INDEX ix_notification_user_created ON app.notification"
    " (organization_id, user_id, created_at DESC, id DESC)",
    "CREATE INDEX ix_notification_read_at ON app.notification (read_at) WHERE read_at IS NOT NULL",
    "ALTER TABLE app.notification ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.notification FORCE ROW LEVEL SECURITY",
    "CREATE POLICY tenant_isolation ON app.notification"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    f"CREATE POLICY notification_recipient ON app.notification AS RESTRICTIVE FOR SELECT"
    f" USING {_RECIPIENT}",
    f"CREATE POLICY notification_recipient_update ON app.notification AS RESTRICTIVE FOR UPDATE"
    f" USING {_RECIPIENT} WITH CHECK {_RECIPIENT}",
    """
    CREATE FUNCTION app.refuse_notification_reread() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF OLD.read_at IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'notification_already_read';
      END IF;
      IF NEW.read_at IS NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'notification_unread';
      END IF;
      RETURN NEW;
    END
    $$
    """,
    "CREATE TRIGGER trg_notification_read_once BEFORE UPDATE ON app.notification"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_notification_reread()",
    """
    CREATE FUNCTION app.refuse_recent_notification_delete() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF OLD.read_at IS NULL OR OLD.read_at >= statement_timestamp() - interval '180 days' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'notification_not_expired';
      END IF;
      RETURN OLD;
    END
    $$
    """,
    "CREATE TRIGGER trg_notification_purge_only BEFORE DELETE ON app.notification"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_recent_notification_delete()",
    "REVOKE ALL ON app.notification FROM PUBLIC",
    "GRANT SELECT, INSERT, DELETE ON app.notification TO app_rw",
    "GRANT UPDATE (read_at) ON app.notification TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.notification",
    "DROP FUNCTION app.refuse_recent_notification_delete()",
    "DROP FUNCTION app.refuse_notification_reread()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
