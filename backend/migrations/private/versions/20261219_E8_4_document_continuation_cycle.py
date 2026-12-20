"""E8.4 `check_document_continuation`: a chain of continuations never loops (DOM-02, H-10).

Revision ID: e8_4_private_continuation_cycle
Revises: e8_2_private_page_errata
Create Date: 2026-12-19

DATABASE_DESIGN.md (`trg_document_continuation_org`), ADR 0053.

- The trigger walks the chain from the new target (the whole organisation, whatever the rights of
  the writer) and refuses with `continuation_cycle` when it meets the document itself.
- A transaction-level advisory lock per organisation serialises the writers of a link: two
  concurrent PATCH (A continues B, B continues A) cannot both pass the walk.
- Only a changed, non-null link is walked; clearing a link needs no check.
"""

# ruff: noqa: S608 - literal DDL, no input enters these statements

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e8_4_private_continuation_cycle"
down_revision: str | Sequence[str] | None = "e8_2_private_page_errata"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _raise(code: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{code}';"


def _function(body: str) -> str:
    return (
        "CREATE OR REPLACE FUNCTION app.check_document_continuation() RETURNS trigger\n"
        "  LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$\n"
        f"BEGIN\n{body}\nEND\n$$"
    )


_SAME_ORG = f"""
  IF NEW.continues_document_id IS NOT NULL AND NOT EXISTS (
       SELECT 1 FROM app.document d
        WHERE d.id = NEW.continues_document_id AND d.organization_id = NEW.organization_id) THEN
    {_raise("continuation_invalid")}
  END IF;"""

_CYCLE = f"""
  IF TG_OP = 'UPDATE' AND NEW.continues_document_id IS NOT NULL
     AND NEW.continues_document_id <> NEW.id  -- a self-link is `ck_document_not_self_continuation`
     AND NEW.continues_document_id IS DISTINCT FROM OLD.continues_document_id THEN
    PERFORM pg_advisory_xact_lock(
      hashtextextended('document_continuation:' || NEW.organization_id::text, 0));
    IF EXISTS (
      WITH RECURSIVE chain(id) AS (
        SELECT NEW.continues_document_id
        UNION
        SELECT d.continues_document_id FROM app.document d JOIN chain c ON d.id = c.id
         WHERE d.organization_id = NEW.organization_id AND d.continues_document_id IS NOT NULL)
      SELECT 1 FROM chain WHERE chain.id = NEW.id) THEN
      {_raise("continuation_cycle")}
    END IF;
  END IF;"""


def upgrade() -> None:
    op.execute(_function(_SAME_ORG + _CYCLE + "\n  RETURN NEW;"))


def downgrade() -> None:
    op.execute(_function(_SAME_ORG + "\n  RETURN NEW;"))
