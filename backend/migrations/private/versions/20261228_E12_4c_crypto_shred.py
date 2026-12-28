"""E12.4c: the cryptographic erasure of a withdrawn page and of what was derived from it (H-02).

Revision ID: e12_4c_private_crypto_shred
Revises: e12_4b_private_withdrawn_guard
Create Date: 2026-12-28

DATABASE_DESIGN.md §10 (`page_key`), §14 (`page_text`, `block_derivative`); ADR 0091. The shred
itself was already allowed by `trg_page_key_shred_once` (E5.4a: `wrapped_dek` non NULL -> NULL,
once); it is now allowed **only** for the page it is meant for, the owner included:

- `trg_page_key_shred_allowed` (AFTER UPDATE, after the checks of the row): the page is
  `withdrawn` and an executed request of the page asks for the erasure (`crypto_shred`), else
  `page_key_shred_refused`.
- Decision A (ADR 0091): the recognised text and the derivatives of a page whose key is erased are
  deleted. `app_rw` gets `DELETE` on `page_text` and `block_derivative`, and
  `trg_page_text_erasure` / `trg_block_derivative_erasure` (BEFORE DELETE) refuse it unless the
  page is `withdrawn` and its key erased (`derived_erasure_refused`). Nothing else ever deletes
  them: an older text stays the record of what an older engine read (E6.2).
- Option 2 (decision of Gael, 28/12/2026, ADR 0091): the text typed into the blocks of such a page
  is emptied too. `app.check_block_immutable` (E5.5, `trg_a_block_immutable`) gains one branch:
  on a `withdrawn` page whose key is erased, an update may set `text_plain` and `caption` to NULL
  and `text_content` to the empty document `{"type": "doc", "content": []}` (NULL is refused to a
  text block by `ck_block_text`); every other column stays as it was. Anything else is still
  `page_sealed`. `app_rw` already holds `UPDATE` on `app.block` (E4.1a). The seal (`page_seal`,
  the manifest in the bucket `archive` with the `content_sha256` of each block) is never touched.

The archive bucket is not touched (INV-1, Object Lock): its objects stay, unreadable without the
key. Reversible: the downgrade takes the rights and triggers away and restores the E5.5 body of
`app.check_block_immutable`; an erased key stays erased, an emptied text stays empty.
"""

from __future__ import annotations

# ruff: noqa: S608 - literal DDL, no input enters these statements
from collections.abc import Sequence

from alembic import op

revision: str = "e12_4c_private_crypto_shred"
down_revision: str | Sequence[str] | None = "e12_4b_private_withdrawn_guard"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _raise(code: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{code}';"


BLOCK_MUTABLE = "ARRAY['status', 'validation_level', 'validated_by', 'validated_at', 'updated_at']"
BLOCK_ERASABLE = "ARRAY['text_content', 'text_plain', 'caption', 'updated_at']"
ERASED_TEXT = """'{"type": "doc", "content": []}'::jsonb"""

# Option 2 (ADR 0091): only on a withdrawn page whose key is erased, and only to empty the text.
TEXT_ERASURE = f"""
  IF TG_OP = 'UPDATE' AND old_state = 'withdrawn' AND new_state = 'withdrawn'
     AND to_jsonb(NEW) - {BLOCK_ERASABLE} = to_jsonb(OLD) - {BLOCK_ERASABLE}
     AND NEW.text_plain IS NULL AND NEW.caption IS NULL
     AND (NEW.text_content IS NOT DISTINCT FROM OLD.text_content
          OR (OLD.type = 'text' AND NEW.text_content = {ERASED_TEXT}))
     AND EXISTS (
       SELECT 1 FROM app.page_key k
        WHERE k.page_id = OLD.page_id AND k.organization_id = OLD.organization_id
          AND k.wrapped_dek IS NULL AND k.shredded_at IS NOT NULL) THEN
    RETURN NEW;
  END IF;"""


def _block_immutable(erasure: str) -> str:
    """`app.check_block_immutable` of E5.5, with `erasure` before the final refusal."""
    return f"""
    CREATE OR REPLACE FUNCTION app.check_block_immutable() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    DECLARE old_state app.page_state; new_state app.page_state;
    BEGIN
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
      END IF;{erasure}
      {_raise("page_sealed")}
    END
    $$
    """


UPGRADE = (
    f"""
    CREATE FUNCTION app.check_page_key_shred_allowed() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      -- H-02, DB-15: a key is erased for a withdrawn page whose executed request asks for it.
      IF NOT EXISTS (
           SELECT 1 FROM app.page p
             JOIN app.page_withdrawal w
               ON w.page_id = p.id AND w.organization_id = p.organization_id
            WHERE p.id = NEW.page_id AND p.organization_id = NEW.organization_id
              AND p.state = 'withdrawn' AND w.executed_at IS NOT NULL AND w.crypto_shred) THEN
        {_raise("page_key_shred_refused")}
      END IF;
      RETURN NULL;
    END
    $$
    """,
    "CREATE TRIGGER trg_page_key_shred_allowed AFTER UPDATE OF wrapped_dek ON app.page_key"
    " FOR EACH ROW WHEN (OLD.wrapped_dek IS NOT NULL AND NEW.wrapped_dek IS NULL)"
    " EXECUTE FUNCTION app.check_page_key_shred_allowed()",
    f"""
    CREATE FUNCTION app.check_derived_erasure() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      -- Decision A (ADR 0091): only what was derived from a page whose key is erased.
      IF NOT EXISTS (
           SELECT 1 FROM app.page p
             JOIN app.page_key k
               ON k.page_id = p.id AND k.organization_id = p.organization_id
            WHERE p.id = OLD.page_id AND p.organization_id = OLD.organization_id
              AND p.state = 'withdrawn'
              AND k.wrapped_dek IS NULL AND k.shredded_at IS NOT NULL) THEN
        {_raise("derived_erasure_refused")}
      END IF;
      RETURN OLD;
    END
    $$
    """,
    "CREATE TRIGGER trg_page_text_erasure BEFORE DELETE ON app.page_text"
    " FOR EACH ROW EXECUTE FUNCTION app.check_derived_erasure()",
    "CREATE TRIGGER trg_block_derivative_erasure BEFORE DELETE ON app.block_derivative"
    " FOR EACH ROW EXECUTE FUNCTION app.check_derived_erasure()",
    "GRANT DELETE ON app.page_text TO app_rw",
    "GRANT DELETE ON app.block_derivative TO app_rw",
    _block_immutable(TEXT_ERASURE),
)

DOWNGRADE = (
    _block_immutable(""),
    "REVOKE DELETE ON app.block_derivative FROM app_rw",
    "REVOKE DELETE ON app.page_text FROM app_rw",
    "DROP TRIGGER trg_block_derivative_erasure ON app.block_derivative",
    "DROP TRIGGER trg_page_text_erasure ON app.page_text",
    "DROP FUNCTION app.check_derived_erasure()",
    "DROP TRIGGER trg_page_key_shred_allowed ON app.page_key",
    "DROP FUNCTION app.check_page_key_shred_allowed()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
