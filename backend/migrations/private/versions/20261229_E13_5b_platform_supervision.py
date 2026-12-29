"""E13.5b: supervision of the platform without content (two SECURITY DEFINER functions).

Revision ID: e13_5b_private_platform_superv
Revises: e13_5a_private_proc_register
Create Date: 2026-12-29

DATABASE_DESIGN.md §15.3, DB-04, DB-25; ADR 0094; INV-4, INV-5, INV-9. The platform context
sees no content table (`app.current_org()` is NULL there). `app_owner` is subject to the forced
RLS too, so these functions never bypass it: they walk the organisations one by one, leave the
platform scope, set `app.current_org_id` to that organisation, count under the existing
`tenant_isolation` policies, and restore `platform_scope = 'on'` and `current_org_id = ''`
before returning. They return an organisation identifier and integers only: never a document,
page, block or file identifier, never a text. No new RLS policy, no BYPASSRLS.

- refused (`42501 PLATFORM_SCOPE_REQUIRED`) unless `app.platform_scope = 'on'`;
- `search_path` fixed to `pg_catalog, pg_temp`, every object schema-qualified;
- `EXECUTE` for `app_rw` only, nothing for PUBLIC.

A failure inside the loop aborts the statement, hence the transaction (or rolls back to the
caller's savepoint, which restores the settings): the scope of an organisation never outlives
the call. Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e13_5b_private_platform_superv"
down_revision: str | Sequence[str] | None = "e13_5a_private_proc_register"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Fixed SQL, written out in full (no interpolation).
UPGRADE = (
    """
    CREATE FUNCTION app.platform_anomalies(since timestamptz)
      RETURNS TABLE (organization_id uuid, checks_failed bigint, checks_uncertain bigint,
                     reports_open bigint, fixity_failures bigint)
      LANGUAGE plpgsql VOLATILE SECURITY DEFINER
      SET search_path = pg_catalog, pg_temp
      AS $$
    #variable_conflict use_column
    DECLARE
      org uuid;
    BEGIN
      IF coalesce(pg_catalog.current_setting('app.platform_scope', true), '') <> 'on' THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'PLATFORM_SCOPE_REQUIRED';
      END IF;
      IF since IS NULL THEN
        RAISE EXCEPTION USING ERRCODE = '22004', MESSAGE = 'SINCE_REQUIRED';
      END IF;
      FOR org IN SELECT o.id FROM app.organization o ORDER BY o.id LOOP
        PERFORM pg_catalog.set_config('app.platform_scope', '', true);
        PERFORM pg_catalog.set_config('app.current_org_id', org::text, true);
        organization_id := org;
        SELECT pg_catalog.count(*) FILTER (WHERE r.outcome = 'failed'),
               pg_catalog.count(*) FILTER (WHERE r.outcome = 'uncertain')
          INTO checks_failed, checks_uncertain
          FROM app.publication_check_result r
          JOIN app.publication_check_run c ON c.id = r.run_id
         WHERE c.started_at >= since;
        SELECT pg_catalog.count(*) INTO reports_open
          FROM app.publication_report p WHERE p.handled_at IS NULL;
        SELECT pg_catalog.count(*) INTO fixity_failures
          FROM app.fixity_check f WHERE f.outcome <> 'ok' AND f.checked_at >= since;
        RETURN NEXT;
      END LOOP;
      PERFORM pg_catalog.set_config('app.current_org_id', '', true);
      PERFORM pg_catalog.set_config('app.platform_scope', 'on', true);
      RETURN;
    END
    $$
    """,
    """
    CREATE FUNCTION app.platform_pilot_metrics()
      RETURNS TABLE (organization_id uuid, archived_pages bigint, active_members bigint)
      LANGUAGE plpgsql VOLATILE SECURITY DEFINER
      SET search_path = pg_catalog, pg_temp
      AS $$
    #variable_conflict use_column
    DECLARE
      org uuid;
    BEGIN
      IF coalesce(pg_catalog.current_setting('app.platform_scope', true), '') <> 'on' THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'PLATFORM_SCOPE_REQUIRED';
      END IF;
      FOR org IN SELECT o.id FROM app.organization o ORDER BY o.id LOOP
        PERFORM pg_catalog.set_config('app.platform_scope', '', true);
        PERFORM pg_catalog.set_config('app.current_org_id', org::text, true);
        organization_id := org;
        SELECT pg_catalog.count(*) INTO archived_pages
          FROM app.page p WHERE p.state = 'archived';
        SELECT pg_catalog.count(*) INTO active_members
          FROM app.membership m JOIN app.app_user u ON u.id = m.user_id
         WHERE m.revoked_at IS NULL AND u.disabled_at IS NULL;
        RETURN NEXT;
      END LOOP;
      PERFORM pg_catalog.set_config('app.current_org_id', '', true);
      PERFORM pg_catalog.set_config('app.platform_scope', 'on', true);
      RETURN;
    END
    $$
    """,
    "ALTER FUNCTION app.platform_anomalies(timestamptz) OWNER TO app_owner",
    "ALTER FUNCTION app.platform_pilot_metrics() OWNER TO app_owner",
    "REVOKE ALL ON FUNCTION app.platform_anomalies(timestamptz) FROM PUBLIC",
    "REVOKE ALL ON FUNCTION app.platform_pilot_metrics() FROM PUBLIC",
    "GRANT EXECUTE ON FUNCTION app.platform_anomalies(timestamptz) TO app_rw",
    "GRANT EXECUTE ON FUNCTION app.platform_pilot_metrics() TO app_rw",
)

DOWNGRADE = (
    "DROP FUNCTION app.platform_pilot_metrics()",
    "DROP FUNCTION app.platform_anomalies(timestamptz)",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
