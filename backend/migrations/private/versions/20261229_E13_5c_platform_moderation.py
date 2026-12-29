"""E13.5c: the operator finds a publication to moderate (two SECURITY DEFINER functions).

Revision ID: e13_5c_private_platform_moder
Revises: e13_5b_private_platform_superv
Create Date: 2026-12-29

DATABASE_DESIGN.md §15.3, DB-04, DB-25; API-11; ADR 0095; INV-3, INV-5, INV-9. The platform
context sees no content table: to suspend or resume a publication, `platform_operator` first
needs the organisation that holds it. On the model of the E13.5b functions (ADR 0094), these
two never bypass the forced RLS: they leave the platform scope, set `app.current_org_id` to one
organisation, read `app.publication` under the existing `tenant_isolation` policy, and restore
`platform_scope = 'on'` and `current_org_id = ''` before returning.

- `app.platform_publication_locate(target)`: the organisations one by one, stopping at
  the first that holds it (the identifier is a primary key);
- `app.platform_publication_find(org_slug, slug)`: the organisation of that slug only, then its
  publication in force with that public slug (DB-18: at most one).

They return `(publication_id, organization_id, state)` for a `published` or `suspended`
publication only: never a document, a title, a text. Refused (`42501 PLATFORM_SCOPE_REQUIRED`)
unless `app.platform_scope = 'on'`; `search_path` fixed to `pg_catalog, pg_temp`; owner
`app_owner`; `EXECUTE` for `app_rw` only, nothing for PUBLIC. Self-contained on purpose.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e13_5c_private_platform_moder"
down_revision: str | Sequence[str] | None = "e13_5b_private_platform_superv"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LOCATE = "app.platform_publication_locate(uuid)"
_FIND = "app.platform_publication_find(text, text)"

# Fixed SQL: only the constant signatures above are interpolated.
UPGRADE = (
    """
    CREATE FUNCTION app.platform_publication_locate(target uuid)
      RETURNS TABLE (publication_id uuid, organization_id uuid, state app.publication_state)
      LANGUAGE plpgsql VOLATILE SECURITY DEFINER
      SET search_path = pg_catalog, pg_temp
      AS $$
    #variable_conflict use_column
    DECLARE
      org uuid;
      found app.publication_state;
    BEGIN
      IF coalesce(pg_catalog.current_setting('app.platform_scope', true), '') <> 'on' THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'PLATFORM_SCOPE_REQUIRED';
      END IF;
      FOR org IN SELECT o.id FROM app.organization o ORDER BY o.id LOOP
        PERFORM pg_catalog.set_config('app.platform_scope', '', true);
        PERFORM pg_catalog.set_config('app.current_org_id', org::text, true);
        SELECT p.state INTO found FROM app.publication p
         WHERE p.id = target AND p.state IN ('published', 'suspended');
        IF found IS NOT NULL THEN
          publication_id := target;
          organization_id := org;
          state := found;
          RETURN NEXT;
          EXIT;
        END IF;
      END LOOP;
      PERFORM pg_catalog.set_config('app.current_org_id', '', true);
      PERFORM pg_catalog.set_config('app.platform_scope', 'on', true);
      RETURN;
    END
    $$
    """,
    """
    CREATE FUNCTION app.platform_publication_find(org_slug text, slug text)
      RETURNS TABLE (publication_id uuid, organization_id uuid, state app.publication_state)
      LANGUAGE plpgsql VOLATILE SECURITY DEFINER
      SET search_path = pg_catalog, pg_temp
      AS $$
    #variable_conflict use_column
    DECLARE
      org uuid;
      found_id uuid;
      found app.publication_state;
    BEGIN
      IF coalesce(pg_catalog.current_setting('app.platform_scope', true), '') <> 'on' THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'PLATFORM_SCOPE_REQUIRED';
      END IF;
      SELECT o.id INTO org FROM app.organization o WHERE o.slug = org_slug;
      IF org IS NOT NULL THEN
        PERFORM pg_catalog.set_config('app.platform_scope', '', true);
        PERFORM pg_catalog.set_config('app.current_org_id', org::text, true);
        SELECT p.id, p.state INTO found_id, found FROM app.publication p
         WHERE p.public_slug = slug AND p.state IN ('published', 'suspended');
        IF found_id IS NOT NULL THEN
          publication_id := found_id;
          organization_id := org;
          state := found;
          RETURN NEXT;
        END IF;
      END IF;
      PERFORM pg_catalog.set_config('app.current_org_id', '', true);
      PERFORM pg_catalog.set_config('app.platform_scope', 'on', true);
      RETURN;
    END
    $$
    """,
    f"ALTER FUNCTION {_LOCATE} OWNER TO app_owner",
    f"ALTER FUNCTION {_FIND} OWNER TO app_owner",
    f"REVOKE ALL ON FUNCTION {_LOCATE} FROM PUBLIC",
    f"REVOKE ALL ON FUNCTION {_FIND} FROM PUBLIC",
    f"GRANT EXECUTE ON FUNCTION {_LOCATE} TO app_rw",
    f"GRANT EXECUTE ON FUNCTION {_FIND} TO app_rw",
)

DOWNGRADE = (
    f"DROP FUNCTION {_FIND}",
    f"DROP FUNCTION {_LOCATE}",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
