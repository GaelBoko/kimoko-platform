"""E8.1 `trg_a_document_sealed`: a document is sealed once, and a sealed document is closed.

Revision ID: e8_1_private_document_seal
Revises: e7_1_private_import
Create Date: 2026-12-18

DATABASE_DESIGN.md §14 (`trg_document_sealed`), DOMAIN_MODEL.md §9.8 (R9, DOM-06, DOM-09), DB-23,
INV-10.

- `trg_a_document_sealed` (BEFORE UPDATE on `document`):
  - a document that is already sealed accepts a change of `internal_visibility` (and of
    `updated_at`, which the touch trigger writes) and nothing else: no unsealing, no new title,
    no other counter (DB-23);
  - the passage to sealed (`sealed_at` set) is refused while a page is still a `draft`
    (`draft_pages_remain`) and while no page is `archived` or `withdrawn` (`no_archived_page`,
    DOM-06; a withdrawn page was archived, R8).
- `check_page_insert` takes a `FOR SHARE` lock on the document before reading `sealed_at`: a page
  inserted by SQL while another transaction seals the document waits for it, then sees it sealed
  (`document_sealed`) instead of slipping a draft into a sealed document (INV-10). The services
  already hold the lock of the document, so nothing changes for them.

The trigger carries the rules; the service of `archiving` (E8.1) checks them first, with the
confirmation text and the reasons the person needs (`draft_page_ids`).
"""

# ruff: noqa: S608 - literal DDL, no input enters these statements
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e8_1_private_document_seal"
down_revision: str | Sequence[str] | None = "e7_1_private_import"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _raise(message: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{message}';"


def _function(name: str, body: str, *, replace: bool = False) -> str:
    create = "CREATE OR REPLACE FUNCTION" if replace else "CREATE FUNCTION"
    return f"""
    {create} app.{name}() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN{body}
    END
    $$
    """


_PAGE_INSERT_BEFORE = f"""
  IF NEW.state <> 'draft' OR NEW.number IS NOT NULL THEN {_raise("page_insert_invalid")} END IF;
  IF EXISTS (SELECT 1 FROM app.document d
              WHERE d.id = NEW.document_id AND d.sealed_at IS NOT NULL) THEN
    {_raise("document_sealed")}
  END IF;
  RETURN NEW;"""

_PAGE_INSERT_AFTER = f"""
  IF NEW.state <> 'draft' OR NEW.number IS NOT NULL THEN {_raise("page_insert_invalid")} END IF;
  PERFORM 1 FROM app.document d WHERE d.id = NEW.document_id FOR SHARE;
  IF EXISTS (SELECT 1 FROM app.document d
              WHERE d.id = NEW.document_id AND d.sealed_at IS NOT NULL) THEN
    {_raise("document_sealed")}
  END IF;
  RETURN NEW;"""

UPGRADE = (
    _function(
        "check_document_sealed",
        f"""
  IF OLD.sealed_at IS NOT NULL THEN
    IF (to_jsonb(NEW) - 'updated_at' - 'internal_visibility')
       IS DISTINCT FROM (to_jsonb(OLD) - 'updated_at' - 'internal_visibility') THEN
      {_raise("document_sealed")}
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.sealed_at IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM app.page p WHERE p.document_id = OLD.id AND p.state = 'draft') THEN
      {_raise("draft_pages_remain")}
    END IF;
    IF NOT EXISTS (SELECT 1 FROM app.page p
                    WHERE p.document_id = OLD.id AND p.state IN ('archived', 'withdrawn')) THEN
      {_raise("no_archived_page")}
    END IF;
  END IF;
  RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_a_document_sealed BEFORE UPDATE ON app.document"
    " FOR EACH ROW EXECUTE FUNCTION app.check_document_sealed()",
    _function("check_page_insert", _PAGE_INSERT_AFTER, replace=True),
)

DOWNGRADE = (
    _function("check_page_insert", _PAGE_INSERT_BEFORE, replace=True),
    "DROP TRIGGER trg_a_document_sealed ON app.document",
    "DROP FUNCTION app.check_document_sealed()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
