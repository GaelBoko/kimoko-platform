"""E2.2b reports of journal chain verifications: `audit_verification` (INV-6, R20).

Revision ID: e2_2b_private_audit_verification
Revises: e2_4_private_invitation_purge
Create Date: 2026-12-04

API_SPECIFICATION.md §8.11 (`POST /audit:verify`, "rapport consultable") and §8.12; decision of
04/12/2026: a dedicated report, readable while pending. One row per verification of one chain:
the daily task `audit.verify_chain` (`scheduled`, no requester) or a request of an `org_admin` /
`platform_operator` (`on_demand`). The journal entry `AUDIT_CHAIN_VERIFIED` stays the proof; the
report is its consultable form and holds identifiers and counts only (no content).

`pending` → `completed`, once: `app_rw` may only update the result columns, and
`trg_audit_verification_final` refuses any change to a completed report
(`audit_verification_final`).
No DELETE right. RLS as `audit_log`: `tenant_isolation`, plus `platform_chain` for the reports of
the `platform` chain (organisation NULL), visible in the platform context only (DB-04).
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e2_2b_private_audit_verification"
down_revision: str | Sequence[str] | None = "e2_4_private_invitation_purge"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE app.audit_verification (
      id               uuid PRIMARY KEY,
      organization_id  uuid CONSTRAINT fk_audit_verification_organization_id
                         REFERENCES app.organization (id),
      chain_id         text NOT NULL,
      kind             text NOT NULL,
      requested_by     uuid CONSTRAINT fk_audit_verification_requested_by
                         REFERENCES app.app_user (id),
      requested_at     timestamptz NOT NULL,
      state            text NOT NULL DEFAULT 'pending',
      completed_at     timestamptz,
      result           text,
      entries_checked  bigint,
      last_seq         bigint,
      broken_seq       bigint,
      reason           text,
      CONSTRAINT ck_audit_verification_chain CHECK (
        chain_id = CASE WHEN organization_id IS NULL THEN 'platform'
                        ELSE 'org:' || organization_id::text END),
      CONSTRAINT ck_audit_verification_kind CHECK (kind IN ('scheduled', 'on_demand')),
      CONSTRAINT ck_audit_verification_requester CHECK (
        (kind = 'on_demand') = (requested_by IS NOT NULL)),
      CONSTRAINT ck_audit_verification_state CHECK (state IN ('pending', 'completed')),
      CONSTRAINT ck_audit_verification_result CHECK (result IN ('valid', 'broken')),
      CONSTRAINT ck_audit_verification_reason CHECK (
        reason IN ('seq_gap', 'prev_hash_mismatch', 'entry_hash_mismatch')),
      CONSTRAINT ck_audit_verification_completed CHECK (
        (state = 'completed') = (completed_at IS NOT NULL AND result IS NOT NULL
                                 AND entries_checked IS NOT NULL AND last_seq IS NOT NULL)),
      CONSTRAINT ck_audit_verification_break CHECK (
        (result IS NOT DISTINCT FROM 'broken') = (broken_seq IS NOT NULL AND reason IS NOT NULL))
    )
    """,
    "CREATE INDEX ix_audit_verification_org_requested"
    " ON app.audit_verification (organization_id, requested_at)",
    "CREATE INDEX ix_audit_verification_requested_by ON app.audit_verification (requested_by)",
    """
    CREATE FUNCTION app.refuse_completed_verification_change() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF OLD.state = 'completed' THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'audit_verification_final';
      END IF;
      RETURN NEW;
    END
    $$
    """,
    "CREATE TRIGGER trg_audit_verification_final BEFORE UPDATE ON app.audit_verification"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_completed_verification_change()",
    "ALTER TABLE app.audit_verification ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.audit_verification FORCE ROW LEVEL SECURITY",
    "CREATE POLICY tenant_isolation ON app.audit_verification"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    """
    CREATE POLICY platform_chain ON app.audit_verification
      USING (organization_id IS NULL
             AND pg_catalog.current_setting('app.platform_scope', true) = 'on')
      WITH CHECK (organization_id IS NULL
                  AND pg_catalog.current_setting('app.platform_scope', true) = 'on')
    """,
    "REVOKE ALL ON app.audit_verification FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.audit_verification TO app_rw",
    "GRANT UPDATE (state, completed_at, result, entries_checked, last_seq, broken_seq, reason)"
    " ON app.audit_verification TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.audit_verification",
    "DROP FUNCTION app.refuse_completed_verification_change()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
