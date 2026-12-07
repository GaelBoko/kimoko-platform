"""E4.5c consents: those of a draft disappear with it (ADR 0026), and a consent touches its draft.

Revision ID: e4_5c_private_draft_consents
Revises: e4_5a_private_source_touch
Create Date: 2026-12-07

`trg_a_consent_immutable`: a consent is still never modified, only revoked once; `DELETE` is now
accepted while every page it concerns is a draft, so deleting a draft is possible
(SECURITY_MODEL.md §14.3). Once a page is archived or withdrawn, nothing is ever deleted.
`trg_consent_same_page`: a consent of a block carries the page of that block, so the rule above
cannot be dodged. `trg_consent_touch_page`: the `ETag` of a draft includes its consents (API-03).
Self-contained: a migration never imports code.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e4_5c_private_draft_consents"
down_revision: str | Sequence[str] | None = "e4_5a_private_source_touch"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFUSE = "RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'consent_immutable';"
_CONCERNED = (
    "SELECT 1 FROM app.page p WHERE p.id IN (OLD.page_id,"
    " (SELECT b.page_id FROM app.block b WHERE b.id = OLD.block_id))"
)


def _immutable(on_delete: str) -> str:
    return f"""
    CREATE OR REPLACE FUNCTION app.check_consent_immutable() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF TG_OP = 'DELETE' THEN
        {on_delete}
      END IF;
      IF OLD.revoked_at IS NOT NULL
         OR (to_jsonb(NEW) - 'revoked_at' - 'revoked_by') IS DISTINCT FROM
            (to_jsonb(OLD) - 'revoked_at' - 'revoked_by') THEN
        {_REFUSE}
      END IF;
      RETURN NEW;
    END
    $$
    """


UPGRADE = (
    _immutable(
        f"""IF EXISTS ({_CONCERNED} AND p.state = 'draft')
           AND NOT EXISTS ({_CONCERNED} AND p.state <> 'draft') THEN
          RETURN OLD;
        END IF;
        {_REFUSE}"""
    ),
    """
    CREATE FUNCTION app.check_consent_same_page() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      IF NEW.block_id IS NOT NULL AND NEW.page_id IS DISTINCT FROM
         (SELECT b.page_id FROM app.block b WHERE b.id = NEW.block_id) THEN
        RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = 'consent_page_mismatch';
      END IF;
      RETURN NEW;
    END
    $$
    """,
    """
    CREATE FUNCTION app.touch_consent_page() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    DECLARE
      concerned uuid := CASE WHEN TG_OP = 'DELETE' THEN OLD.page_id ELSE NEW.page_id END;
    BEGIN
      UPDATE app.page SET updated_at = now() WHERE id = concerned AND state = 'draft';
      RETURN NULL;
    END
    $$
    """,
    "REVOKE ALL ON FUNCTION app.check_consent_same_page(), app.touch_consent_page() FROM PUBLIC",
    "CREATE TRIGGER trg_consent_same_page BEFORE INSERT ON app.consent"
    " FOR EACH ROW EXECUTE FUNCTION app.check_consent_same_page()",
    "CREATE TRIGGER trg_consent_touch_page AFTER INSERT OR UPDATE OR DELETE ON app.consent"
    " FOR EACH ROW EXECUTE FUNCTION app.touch_consent_page()",
    "GRANT DELETE ON app.consent TO app_rw",
)

DOWNGRADE = (
    "REVOKE DELETE ON app.consent FROM app_rw",
    "DROP TRIGGER trg_consent_touch_page ON app.consent",
    "DROP TRIGGER trg_consent_same_page ON app.consent",
    "DROP FUNCTION app.touch_consent_page()",
    "DROP FUNCTION app.check_consent_same_page()",
    _immutable(_REFUSE),
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
