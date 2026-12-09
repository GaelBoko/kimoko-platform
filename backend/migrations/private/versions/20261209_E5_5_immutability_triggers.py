"""E5.5 immutability of archived pages, derived document state, INV-7 on documented facts.

Revision ID: e5_5_private_immutability
Revises: e5_4a_private_page_seal_key
Create Date: 2026-12-09

DATABASE_DESIGN.md §14; ADR 0030 (INV-7); INV-1, INV-2, DB-22, H-22, R8. Triggers only, no table.

- `trg_a_page_immutable`: a page that is not a draft is never deleted; the only transitions out of
  `draft` / `archived` are `draft -> archived` (the number must be `document.next_page_number - 1`,
  so the service increments the counter first, DB-22) and `archived -> withdrawn` (nothing else
  changes but `updated_at`, H-02). `withdrawn` is final.
- `trg_a_block_immutable`, `trg_a_block_source_immutable`: nothing is added, changed or removed
  under a page that is not a draft; only `status`, `validation_level`, `validated_by`,
  `validated_at` and `updated_at` of a block may change (a claim's status is not its content).
- `trg_document_state`: `document.state` follows the pages (R8).
- `trg_documented_fact_requires_source` (+ `trg_block_source_documented_fact`,
  `trg_source_documented_fact`): deferred constraint triggers (ADR 0030). The pack's triggers are
  named `trg_*_immutable`; here the `trg_a_` prefix of E4 (`trg_a_page_insert_position`, ...)
  makes them run before `trg_z_touch_updated_at`.
Not covered, E12: a page that is withdrawn (H-02) after being the only source of a block.
"""

# ruff: noqa: S608 - literal DDL, no input enters these statements
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e5_5_private_immutability"
down_revision: str | Sequence[str] | None = "e5_4a_private_page_seal_key"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BLOCK_MUTABLE = "ARRAY['status', 'validation_level', 'validated_by', 'validated_at', 'updated_at']"


def _function(name: str, declare: str, body: str) -> str:
    return (
        f"CREATE FUNCTION app.{name}() RETURNS trigger\n"
        "  LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$\n"
        f"{declare}\nBEGIN\n{body}\nEND\n$$"
    )


def _raise(code: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{code}';"


UPGRADE = (
    _function(
        "check_page_immutable",
        "DECLARE next_number integer;",
        f"""
  IF TG_OP = 'DELETE' THEN
    IF OLD.state <> 'draft' THEN {_raise("page_sealed")} END IF;
    RETURN OLD;
  END IF;
  IF OLD.state = 'draft' THEN
    IF NEW.state = 'archived' THEN
      IF NEW.id <> OLD.id OR NEW.organization_id <> OLD.organization_id
         OR NEW.document_id <> OLD.document_id OR NEW.created_by <> OLD.created_by
         OR NEW.created_at <> OLD.created_at THEN
        {_raise("page_sealed")}
      END IF;
      SELECT d.next_page_number INTO next_number FROM app.document d WHERE d.id = NEW.document_id;
      IF NEW.number IS DISTINCT FROM next_number - 1 THEN {_raise("page_number_invalid")} END IF;
    ELSIF NEW.state <> 'draft' THEN
      {_raise("page_sealed")}
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state = 'archived' AND NEW.state = 'withdrawn'
     AND to_jsonb(NEW) - ARRAY['state', 'updated_at'] = to_jsonb(OLD) - ARRAY['state', 'updated_at']
  THEN
    RETURN NEW;
  END IF;
  {_raise("page_sealed")}""",
    ),
    "CREATE TRIGGER trg_a_page_immutable BEFORE UPDATE OR DELETE ON app.page"
    " FOR EACH ROW EXECUTE FUNCTION app.check_page_immutable()",
    _function(
        "check_block_immutable",
        "DECLARE old_state app.page_state; new_state app.page_state;",
        f"""
  IF TG_OP <> 'INSERT' THEN
    SELECT p.state INTO old_state FROM app.page p WHERE p.id = OLD.page_id;
  END IF;
  IF TG_OP <> 'DELETE' THEN
    SELECT p.state INTO new_state FROM app.page p WHERE p.id = NEW.page_id;
  END IF;
  IF COALESCE(old_state, 'draft') = 'draft' AND COALESCE(new_state, 'draft') = 'draft' THEN
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
  END IF;
  IF TG_OP = 'UPDATE'
     AND to_jsonb(NEW) - {BLOCK_MUTABLE} = to_jsonb(OLD) - {BLOCK_MUTABLE} THEN
    RETURN NEW;
  END IF;
  {_raise("page_sealed")}""",
    ),
    "CREATE TRIGGER trg_a_block_immutable BEFORE INSERT OR UPDATE OR DELETE ON app.block"
    " FOR EACH ROW EXECUTE FUNCTION app.check_block_immutable()",
    _function(
        "check_block_source_immutable",
        "DECLARE page_state app.page_state;",
        f"""
  IF TG_OP <> 'INSERT' THEN
    SELECT p.state INTO page_state FROM app.block b JOIN app.page p ON p.id = b.page_id
     WHERE b.id = OLD.block_id;
    IF page_state IS NOT NULL AND page_state <> 'draft' THEN {_raise("page_sealed")} END IF;
  END IF;
  IF TG_OP <> 'DELETE' THEN
    SELECT p.state INTO page_state FROM app.block b JOIN app.page p ON p.id = b.page_id
     WHERE b.id = NEW.block_id;
    IF page_state IS NOT NULL AND page_state <> 'draft' THEN {_raise("page_sealed")} END IF;
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;""",
    ),
    "CREATE TRIGGER trg_a_block_source_immutable BEFORE INSERT OR UPDATE OR DELETE"
    " ON app.block_source FOR EACH ROW EXECUTE FUNCTION app.check_block_source_immutable()",
    _function(
        "refresh_document_state",
        "DECLARE target uuid; computed app.document_state;",
        """
  target := CASE WHEN TG_OP = 'DELETE' THEN OLD.document_id ELSE NEW.document_id END;
  SELECT CASE
           WHEN d.sealed_at IS NOT NULL THEN 'sealed'::app.document_state
           WHEN EXISTS (SELECT 1 FROM app.page p WHERE p.document_id = d.id
                         AND p.state IN ('archived', 'withdrawn'))
             THEN 'archived'::app.document_state
           ELSE 'in_construction'::app.document_state
         END
    INTO computed FROM app.document d WHERE d.id = target;
  UPDATE app.document SET state = computed WHERE id = target AND state <> computed;
  RETURN NULL;""",
    ),
    "CREATE TRIGGER trg_document_state AFTER INSERT OR DELETE OR UPDATE OF state ON app.page"
    " FOR EACH ROW EXECUTE FUNCTION app.refresh_document_state()",
    _function(
        "check_documented_fact_source",
        "DECLARE ids uuid[]; one uuid;",
        f"""
  IF TG_TABLE_NAME = 'block' THEN
    ids := ARRAY[NEW.id];
  ELSIF TG_TABLE_NAME = 'block_source' THEN
    ids := CASE TG_OP WHEN 'INSERT' THEN ARRAY[NEW.block_id]
                      WHEN 'DELETE' THEN ARRAY[OLD.block_id]
                      ELSE ARRAY[OLD.block_id, NEW.block_id] END;
  ELSE
    SELECT array_agg(bs.block_id) INTO ids FROM app.block_source bs WHERE bs.source_id = NEW.id;
  END IF;
  FOR one IN SELECT unnest(ids) LOOP
    IF EXISTS (SELECT 1 FROM app.block b WHERE b.id = one
                AND b.origin IN ('ai', 'human_ai') AND b.status = 'documented_fact')
       AND NOT EXISTS (SELECT 1 FROM app.block_source bs
                         JOIN app.source s ON s.id = bs.source_id
                         JOIN app.page p ON p.id = s.archived_page_id
                        WHERE bs.block_id = one AND p.state = 'archived') THEN
      {_raise("documented_fact_requires_archived_source")}
    END IF;
  END LOOP;
  RETURN NULL;""",
    ),
    "CREATE CONSTRAINT TRIGGER trg_documented_fact_requires_source"
    " AFTER INSERT OR UPDATE ON app.block DEFERRABLE INITIALLY DEFERRED"
    " FOR EACH ROW EXECUTE FUNCTION app.check_documented_fact_source()",
    "CREATE CONSTRAINT TRIGGER trg_block_source_documented_fact"
    " AFTER INSERT OR UPDATE OR DELETE ON app.block_source DEFERRABLE INITIALLY DEFERRED"
    " FOR EACH ROW EXECUTE FUNCTION app.check_documented_fact_source()",
    "CREATE CONSTRAINT TRIGGER trg_source_documented_fact"
    " AFTER UPDATE OF archived_page_id ON app.source DEFERRABLE INITIALLY DEFERRED"
    " FOR EACH ROW EXECUTE FUNCTION app.check_documented_fact_source()",
)

DOWNGRADE = (
    "DROP TRIGGER trg_source_documented_fact ON app.source",
    "DROP TRIGGER trg_block_source_documented_fact ON app.block_source",
    "DROP TRIGGER trg_documented_fact_requires_source ON app.block",
    "DROP FUNCTION app.check_documented_fact_source()",
    "DROP TRIGGER trg_document_state ON app.page",
    "DROP FUNCTION app.refresh_document_state()",
    "DROP TRIGGER trg_a_block_source_immutable ON app.block_source",
    "DROP FUNCTION app.check_block_source_immutable()",
    "DROP TRIGGER trg_a_block_immutable ON app.block",
    "DROP FUNCTION app.check_block_immutable()",
    "DROP TRIGGER trg_a_page_immutable ON app.page",
    "DROP FUNCTION app.check_page_immutable()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
