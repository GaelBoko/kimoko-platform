"""E12.4a: the exceptional withdrawal of an archived page, asked then approved twice (H-02).

Revision ID: e12_4a_private_page_withdrawal
Revises: e12_1c2_private_pub_options
Create Date: 2026-12-28

DATABASE_DESIGN.md §10 (`page_withdrawal`, DB-15); DOMAIN_MODEL.md §5.10; ADR 0088. The request
only: its execution (the page moves to `withdrawn`) is E12.4b, the crypto-shredding E12.4c.

- Type `withdrawal_reason` and table `page_withdrawal` at the reference DDL, with composite keys
  `(…, organization_id)` (a request never names a page of another organisation), the four checks
  of the reference and three more: an approval is a person and a date together, the texts are not
  blank.
- `uq_page_withdrawal_open`: one open request per page (`WITHDRAWAL_ALREADY_OPEN`).
- `trg_page_withdrawal_page` (BEFORE INSERT): the page is `archived`, else `page_not_archived`.
- `trg_page_withdrawal_once` (BEFORE UPDATE): an approval, the execution and the cancellation are
  each written once (NULL -> value), the rest never changes, and nothing changes any more once the
  request is executed or cancelled (`withdrawal_immutable`, a defect of the code).
- `trg_a_page_withdrawal_no_delete` (+ `_truncate`): a request is never deleted, the owner
  included: it is the trace of an irreversible decision (H-02).
- `app_rw`: SELECT, INSERT, and UPDATE of the approval, execution and cancellation columns only.
"""

from __future__ import annotations

# ruff: noqa: S608 - literal DDL, no input enters these statements
from collections.abc import Sequence

from alembic import op

revision: str = "e12_4a_private_page_withdrawal"
down_revision: str | Sequence[str] | None = "e12_1c2_private_pub_options"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _raise(code: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{code}';"


_ONCE_COLUMNS = (
    "approved_by_admin",
    "approved_by_admin_at",
    "approved_by_archivist",
    "approved_by_archivist_at",
    "executed_at",
    "cancelled_at",
)
_FROZEN_COLUMNS = (
    "id",
    "organization_id",
    "page_id",
    "reason_code",
    "reason_text",
    "public_notice",
    "requested_by",
    "requested_at",
    "crypto_shred",
)
_ONCE = " OR ".join(
    f"(OLD.{c} IS NOT NULL AND NEW.{c} IS DISTINCT FROM OLD.{c})" for c in _ONCE_COLUMNS
)
_FROZEN = " OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in _FROZEN_COLUMNS)

UPGRADE = (
    "CREATE TYPE app.withdrawal_reason AS ENUM"
    " ('legal_obligation', 'personal_data', 'sacred_knowledge')",
    """
    CREATE TABLE app.page_withdrawal (
      id                        uuid CONSTRAINT pk_page_withdrawal PRIMARY KEY,
      organization_id           uuid NOT NULL CONSTRAINT fk_page_withdrawal_organization_id
                                  REFERENCES app.organization (id),
      page_id                   uuid NOT NULL,
      reason_code               app.withdrawal_reason NOT NULL,
      reason_text               text NOT NULL,
      public_notice             text NOT NULL,
      requested_by              uuid NOT NULL CONSTRAINT fk_page_withdrawal_requested_by
                                  REFERENCES app.app_user (id),
      requested_at              timestamptz NOT NULL DEFAULT now(),
      approved_by_admin         uuid CONSTRAINT fk_page_withdrawal_approved_by_admin
                                  REFERENCES app.app_user (id),
      approved_by_admin_at      timestamptz,
      approved_by_archivist     uuid CONSTRAINT fk_page_withdrawal_approved_by_archivist
                                  REFERENCES app.app_user (id),
      approved_by_archivist_at  timestamptz,
      executed_at               timestamptz,
      crypto_shred              boolean NOT NULL DEFAULT false,
      cancelled_at              timestamptz,
      CONSTRAINT fk_page_withdrawal_page FOREIGN KEY (page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT uq_page_withdrawal_id_org UNIQUE (id, organization_id),
      CONSTRAINT ck_withdrawal_distinct_approvers
        CHECK (approved_by_admin IS NULL OR approved_by_archivist IS NULL
               OR approved_by_admin <> approved_by_archivist),
      CONSTRAINT ck_withdrawal_executed_needs_both
        CHECK (executed_at IS NULL
               OR (approved_by_admin IS NOT NULL AND approved_by_archivist IS NOT NULL)),
      CONSTRAINT ck_withdrawal_shred_reason
        CHECK (NOT crypto_shred OR reason_code IN ('legal_obligation', 'personal_data')),
      CONSTRAINT ck_withdrawal_not_both
        CHECK (NOT (executed_at IS NOT NULL AND cancelled_at IS NOT NULL)),
      CONSTRAINT ck_withdrawal_admin_pair
        CHECK ((approved_by_admin IS NULL) = (approved_by_admin_at IS NULL)),
      CONSTRAINT ck_withdrawal_archivist_pair
        CHECK ((approved_by_archivist IS NULL) = (approved_by_archivist_at IS NULL)),
      CONSTRAINT ck_withdrawal_texts
        CHECK (length(btrim(reason_text)) > 0 AND length(btrim(public_notice)) > 0)
    )
    """,
    # One open request per page (DATABASE_DESIGN.md §10).
    "CREATE UNIQUE INDEX uq_page_withdrawal_open ON app.page_withdrawal (page_id)"
    " WHERE executed_at IS NULL AND cancelled_at IS NULL",
    "CREATE INDEX ix_page_withdrawal_org_requested ON app.page_withdrawal"
    " (organization_id, requested_at DESC, id DESC)",
    "CREATE INDEX ix_page_withdrawal_page ON app.page_withdrawal (page_id, organization_id)",
    f"""
    CREATE FUNCTION app.check_page_withdrawal_page() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      -- A row of another organisation is the policy's to refuse (`WITH CHECK`), not ours.
      IF NEW.organization_id IS DISTINCT FROM app.current_org() THEN
        RETURN NEW;
      END IF;
      -- H-02: only an archived page is withdrawn; a draft is deleted, a withdrawn page stays so.
      IF NOT EXISTS (
           SELECT 1 FROM app.page p
            WHERE p.id = NEW.page_id AND p.organization_id = NEW.organization_id
              AND p.state = 'archived') THEN
        {_raise("page_not_archived")}
      END IF;
      RETURN NEW;
    END
    $$
    """,
    "CREATE TRIGGER trg_page_withdrawal_page BEFORE INSERT ON app.page_withdrawal"
    " FOR EACH ROW EXECUTE FUNCTION app.check_page_withdrawal_page()",
    f"""
    CREATE FUNCTION app.check_page_withdrawal_once() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF OLD.executed_at IS NOT NULL OR OLD.cancelled_at IS NOT NULL
         OR {_ONCE} OR {_FROZEN} THEN
        {_raise("withdrawal_immutable")}
      END IF;
      RETURN NEW;
    END
    $$
    """,
    "CREATE TRIGGER trg_page_withdrawal_once BEFORE UPDATE ON app.page_withdrawal"
    " FOR EACH ROW EXECUTE FUNCTION app.check_page_withdrawal_once()",
    f"""
    CREATE FUNCTION app.refuse_page_withdrawal_delete() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      {_raise("withdrawal_immutable")}
    END
    $$
    """,
    "CREATE TRIGGER trg_a_page_withdrawal_no_delete BEFORE DELETE ON app.page_withdrawal"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_page_withdrawal_delete()",
    "CREATE TRIGGER trg_a_page_withdrawal_no_delete_truncate BEFORE TRUNCATE"
    " ON app.page_withdrawal FOR EACH STATEMENT"
    " EXECUTE FUNCTION app.refuse_page_withdrawal_delete()",
    # --- RLS and rights (text of `kimoko.core.migrations.enable_tenant_rls`, frozen here) ----
    "ALTER TABLE app.page_withdrawal ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE app.page_withdrawal FORCE ROW LEVEL SECURITY",
    "CREATE POLICY tenant_isolation ON app.page_withdrawal"
    " USING (organization_id = app.current_org())"
    " WITH CHECK (organization_id = app.current_org())",
    "REVOKE ALL ON app.page_withdrawal FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.page_withdrawal TO app_rw",
    "GRANT UPDATE (" + ", ".join(_ONCE_COLUMNS) + ") ON app.page_withdrawal TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.page_withdrawal",
    "DROP FUNCTION app.refuse_page_withdrawal_delete()",
    "DROP FUNCTION app.check_page_withdrawal_once()",
    "DROP FUNCTION app.check_page_withdrawal_page()",
    "DROP TYPE app.withdrawal_reason",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
