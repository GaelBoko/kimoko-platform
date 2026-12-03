"""E2.1a business journal: `audit_log`, append-only and chained (R20, INV-6).

Revision ID: e2_1_private_audit_log
Revises: e1_5_private_invitation
Create Date: 2026-12-03

DATABASE_DESIGN.md §13.1, §14 (`trg_append_only`, DB-24), §4.4. One chain per organisation
(`org:<uuid>`) plus the `platform` chain (organisation NULL). Hashes are computed by `core.audit`
(E2.1b), never in SQL; the checks below only pin their shape.

Append-only twice (INV-6): `app_rw` gets SELECT and INSERT only, and the trigger
`trg_a_append_only` refuses UPDATE, DELETE and TRUNCATE for every role, the owner included
(`append_only`, an INTERNAL_ERROR: reaching it is a defect). The function is shared with the
other append-only tables of the pack (`page_seal`, `status_change`, ...).

RLS: `tenant_isolation` (same shape as every tenant table) plus `platform_chain`, which opens the
rows without organisation in the platform context only (DB-04). Together they are the policy
`audit_tenant` of §4.4, split so that the generic RLS test keeps checking `tenant_isolation`.
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e2_1_private_audit_log"
down_revision: str | Sequence[str] | None = "e1_5_private_invitation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE FUNCTION app.refuse_append_only() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'append_only';
    END
    $$
    """,
    """
    CREATE TABLE app.audit_log (
      id               uuid CONSTRAINT pk_audit_log PRIMARY KEY,
      chain_id         text NOT NULL,
      seq              bigint NOT NULL,
      occurred_at      timestamptz NOT NULL,
      organization_id  uuid CONSTRAINT fk_audit_log_organization_id
                       REFERENCES app.organization (id),
      actor_id         uuid CONSTRAINT fk_audit_log_actor_id REFERENCES app.app_user (id),
      actor_role       text,
      actor_system     text,
      operation        text NOT NULL,
      object_type      text NOT NULL,
      object_id        uuid,
      details          jsonb NOT NULL DEFAULT '{}'::jsonb,
      prev_hash        char(64) NOT NULL,
      entry_hash       char(64) NOT NULL,
      CONSTRAINT uq_audit_chain_seq UNIQUE (chain_id, seq),
      CONSTRAINT ck_audit_seq CHECK (seq >= 1),
      CONSTRAINT ck_audit_chain_org CHECK ((chain_id = 'platform') = (organization_id IS NULL)),
      CONSTRAINT ck_audit_chain_id CHECK (
        chain_id = 'platform' OR chain_id = 'org:' || organization_id::text),
      CONSTRAINT ck_audit_actor CHECK (actor_id IS NOT NULL OR actor_system IS NOT NULL),
      CONSTRAINT ck_audit_actor_system CHECK (actor_system ~ '^system:[a-z][a-z0-9_-]*$'),
      CONSTRAINT ck_audit_operation CHECK (operation ~ '^[A-Z][A-Z0-9_]*$'),
      CONSTRAINT ck_audit_object_type CHECK (object_type ~ '^[a-z][a-z0-9_]*$'),
      CONSTRAINT ck_audit_details CHECK (jsonb_typeof(details) = 'object'),
      CONSTRAINT ck_audit_prev_hash CHECK (prev_hash ~ '^[0-9a-f]{64}$'),
      CONSTRAINT ck_audit_entry_hash CHECK (entry_hash ~ '^[0-9a-f]{64}$'),
      CONSTRAINT ck_audit_first_entry CHECK ((seq = 1) = (prev_hash = repeat('0', 64)))
    )
    """,
    "CREATE INDEX ix_audit_org_time ON app.audit_log (organization_id, occurred_at)",
    "CREATE INDEX ix_audit_org_object ON app.audit_log (organization_id, object_type, object_id)",
    "CREATE INDEX ix_audit_log_actor_id ON app.audit_log (actor_id)",
    # `a` runs it before any other trigger of the same moment (DB-24).
    "CREATE TRIGGER trg_a_append_only BEFORE UPDATE OR DELETE ON app.audit_log"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_append_only()",
    "CREATE TRIGGER trg_a_append_only_truncate BEFORE TRUNCATE ON app.audit_log"
    " FOR EACH STATEMENT EXECUTE FUNCTION app.refuse_append_only()",
    "ALTER TABLE app.audit_log ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.audit_log FORCE ROW LEVEL SECURITY",
    "CREATE POLICY tenant_isolation ON app.audit_log"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    """
    CREATE POLICY platform_chain ON app.audit_log
      USING (organization_id IS NULL
             AND pg_catalog.current_setting('app.platform_scope', true) = 'on')
      WITH CHECK (organization_id IS NULL
                  AND pg_catalog.current_setting('app.platform_scope', true) = 'on')
    """,
    "REVOKE ALL ON app.audit_log FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.audit_log TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.audit_log",
    "DROP FUNCTION app.refuse_append_only()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
