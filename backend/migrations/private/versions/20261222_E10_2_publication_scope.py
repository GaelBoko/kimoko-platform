"""E10.2a scope of a publication request: archived targets only, frozen once submitted.

Revision ID: e10_2_private_publication_scope
Revises: e10_1_private_publication
Create Date: 2026-12-22

DATABASE_DESIGN.md §12, §23 (`trg_publication_scope_archived`), INV-3; ADR 0058.

- `trg_publication_scope_archived` (BEFORE INSERT on `publication_scope_item`): a `page` target is
  `archived`, a `block` target belongs to an `archived` page, whether the item excludes it or not
  (`scope_not_archived`). It is in the reference of §23 and was left out of E10.1.
- `trg_publication_scope_draft` (BEFORE INSERT OR DELETE): the scope of a request changes only
  while the request is `draft` (`publication_scope_frozen`). It is the database's copy of the freeze
  of the service: once submitted, the scope the author sent is the one that is authorised.
- Both triggers leave a row of another organisation to the RLS policy, which refuses it with its own
  error (`tests/security/test_rls_tenant_tables.py` expects that one).
- A target that is empty or unknown to the organisation is the CHECK's or the composite foreign
  key's to refuse: the trigger only speaks of a page or block that exists and is not archived.
- `app_rw` gets `DELETE` on `publication_scope_item`, which E10.1 left to this task: a draft's scope
  is replaced as a whole, and the trigger above refuses the deletion of anything else.
"""

# ruff: noqa: S608 - literal DDL, no input enters these statements

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e10_2_private_publication_scope"
down_revision: str | Sequence[str] | None = "e10_1_private_publication"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _raise(code: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{code}';"


UPGRADE = (
    f"""
    CREATE FUNCTION app.check_publication_scope_archived() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      -- A row of another organisation is the policy's to refuse (`WITH CHECK`), not ours.
      IF NEW.organization_id IS DISTINCT FROM app.current_org() THEN
        RETURN NEW;
      END IF;
      IF NEW.item_type = 'page' AND EXISTS (
           SELECT 1 FROM app.page p
            WHERE p.id = NEW.page_id AND p.organization_id = NEW.organization_id
              AND p.state <> 'archived') THEN
        {_raise("scope_not_archived")}
      END IF;
      IF NEW.item_type = 'block' AND EXISTS (
           SELECT 1 FROM app.block b JOIN app.page p
             ON p.id = b.page_id AND p.organization_id = b.organization_id
            WHERE b.id = NEW.block_id AND b.organization_id = NEW.organization_id
              AND p.state <> 'archived') THEN
        {_raise("scope_not_archived")}
      END IF;
      RETURN NEW;
    END
    $$
    """,
    "CREATE TRIGGER trg_publication_scope_archived BEFORE INSERT ON app.publication_scope_item"
    " FOR EACH ROW EXECUTE FUNCTION app.check_publication_scope_archived()",
    f"""
    CREATE FUNCTION app.check_publication_scope_draft() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    DECLARE
      target_id uuid;
      target_org uuid;
    BEGIN
      IF TG_OP = 'DELETE' THEN
        target_id := OLD.request_id; target_org := OLD.organization_id;
      ELSE
        target_id := NEW.request_id; target_org := NEW.organization_id;
      END IF;
      IF target_org IS DISTINCT FROM app.current_org() THEN
        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;  -- the policy refuses it
      END IF;
      IF NOT EXISTS (
           SELECT 1 FROM app.publication_request r
            WHERE r.id = target_id AND r.organization_id = target_org AND r.state = 'draft') THEN
        {_raise("publication_scope_frozen")}
      END IF;
      RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
    END
    $$
    """,
    "CREATE TRIGGER trg_publication_scope_draft BEFORE INSERT OR DELETE"
    " ON app.publication_scope_item"
    " FOR EACH ROW EXECUTE FUNCTION app.check_publication_scope_draft()",
    "GRANT DELETE ON app.publication_scope_item TO app_rw",
)

DOWNGRADE = (
    "REVOKE DELETE ON app.publication_scope_item FROM app_rw",
    "DROP TRIGGER trg_publication_scope_draft ON app.publication_scope_item",
    "DROP FUNCTION app.check_publication_scope_draft()",
    "DROP TRIGGER trg_publication_scope_archived ON app.publication_scope_item",
    "DROP FUNCTION app.check_publication_scope_archived()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
