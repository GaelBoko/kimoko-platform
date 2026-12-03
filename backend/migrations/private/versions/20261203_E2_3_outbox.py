"""E2.3a transactional outbox: `outbox_event` and `processed_event` (ARCH-04, DB-03, DB-21).

Revision ID: e2_3_private_outbox
Revises: e2_1_private_audit_log
Create Date: 2026-12-03

DATABASE_DESIGN.md §13.2, §14 (`trg_outbox_notify`), §4.3 (global tables, DB-03). Events are
written by `core.events` in the transaction of the business operation; the dispatcher (E2.3b)
reads every organisation, hence no RLS: the rows carry identifiers and metadata only.

Additions to the reference DDL (DATABASE_DESIGN.md §13.2 updated):
- `actor_id`, `actor_system`: the actor is one of the common fields of every event
  (DOMAIN_MODEL.md §11; ROADMAP.md §2 "le journal et l'outbox portent organization_id et
  l'acteur"), same shape as `audit_log`;
- shape checks, foreign keys and their indexes, an index for the purge of DB-21;
- tracking columns only are updatable by `app_rw` (column GRANT, DB-21), and a pending event
  cannot be deleted (`trg_outbox_keep_pending`): only dispatched events are ever purged.

`processed_event` has no foreign key to `outbox_event`: both are purged independently (90 days)
and a handler's ledger must not depend on where the event came from (bus in phase 4).
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e2_3_private_outbox"
down_revision: str | Sequence[str] | None = "e2_1_private_audit_log"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE app.outbox_event (
      id               uuid CONSTRAINT pk_outbox_event PRIMARY KEY,
      organization_id  uuid CONSTRAINT fk_outbox_event_organization_id
                       REFERENCES app.organization (id),
      actor_id         uuid CONSTRAINT fk_outbox_event_actor_id REFERENCES app.app_user (id),
      actor_system     text,
      event_type       text NOT NULL,
      event_version    smallint NOT NULL DEFAULT 1,
      aggregate_type   text NOT NULL,
      aggregate_id     uuid NOT NULL,
      payload          jsonb NOT NULL,
      correlation_id   text,
      occurred_at      timestamptz NOT NULL DEFAULT now(),
      dispatched_at    timestamptz,
      attempts         integer NOT NULL DEFAULT 0,
      last_error       text,
      CONSTRAINT ck_outbox_event_actor CHECK (actor_id IS NOT NULL OR actor_system IS NOT NULL),
      CONSTRAINT ck_outbox_event_actor_system CHECK (
        actor_system ~ '^system:[a-z][a-z0-9_-]*$'),
      CONSTRAINT ck_outbox_event_type CHECK (event_type ~ '^[A-Z][A-Za-z0-9]*$'),
      CONSTRAINT ck_outbox_event_version CHECK (event_version >= 1),
      CONSTRAINT ck_outbox_event_aggregate_type CHECK (aggregate_type ~ '^[a-z][a-z0-9_]*$'),
      CONSTRAINT ck_outbox_event_payload CHECK (jsonb_typeof(payload) = 'object'),
      CONSTRAINT ck_outbox_event_correlation_id CHECK (length(correlation_id) <= 128),
      CONSTRAINT ck_outbox_event_attempts CHECK (attempts >= 0),
      CONSTRAINT ck_outbox_event_last_error CHECK (length(last_error) <= 200)
    )
    """,
    "CREATE INDEX ix_outbox_pending ON app.outbox_event (occurred_at) WHERE dispatched_at IS NULL",
    "CREATE INDEX ix_outbox_dispatched ON app.outbox_event (dispatched_at)"
    " WHERE dispatched_at IS NOT NULL",
    "CREATE INDEX ix_outbox_event_organization_id ON app.outbox_event (organization_id)",
    "CREATE INDEX ix_outbox_event_actor_id ON app.outbox_event (actor_id)",
    """
    CREATE FUNCTION app.notify_outbox() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      PERFORM pg_notify('outbox', '');
      RETURN NULL;
    END
    $$
    """,
    "CREATE TRIGGER trg_outbox_notify AFTER INSERT ON app.outbox_event"
    " FOR EACH STATEMENT EXECUTE FUNCTION app.notify_outbox()",
    """
    CREATE FUNCTION app.refuse_pending_outbox_delete() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF OLD.dispatched_at IS NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'outbox_pending';
      END IF;
      RETURN OLD;
    END
    $$
    """,
    "CREATE TRIGGER trg_outbox_keep_pending BEFORE DELETE ON app.outbox_event"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_pending_outbox_delete()",
    "REVOKE ALL ON app.outbox_event FROM PUBLIC",
    "GRANT SELECT, INSERT, DELETE ON app.outbox_event TO app_rw",
    "GRANT UPDATE (dispatched_at, attempts, last_error) ON app.outbox_event TO app_rw",
    r"""
    CREATE TABLE app.processed_event (
      event_id      uuid NOT NULL,
      handler_name  text NOT NULL,
      processed_at  timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT pk_processed_event PRIMARY KEY (event_id, handler_name),
      CONSTRAINT ck_processed_event_handler_name CHECK (
        handler_name ~ '^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$')
    )
    """,
    "CREATE INDEX ix_processed_event_processed_at ON app.processed_event (processed_at)",
    "REVOKE ALL ON app.processed_event FROM PUBLIC",
    "GRANT SELECT, INSERT, DELETE ON app.processed_event TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.processed_event",
    "DROP TABLE app.outbox_event",
    "DROP FUNCTION app.refuse_pending_outbox_delete()",
    "DROP FUNCTION app.notify_outbox()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
