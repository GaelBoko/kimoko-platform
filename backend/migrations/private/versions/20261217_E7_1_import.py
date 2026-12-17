"""E7.1 `imported_file` and `import_page_preview`: a file imported to become a document.

Revision ID: e7_1_private_import
Revises: e6_3a_private_block_derivative
Create Date: 2026-12-17

DATABASE_DESIGN.md §11, DOMAIN_MODEL.md §5.9, §6.3, §9.10 (R10 to R13, DOM-10), ADR 0047.

Two deviations from the reference DDL, both in ADR 0047:
- the state `accepting` (asynchronous acceptance, API-15) joins `import_state`, created here with
  it, so no `ALTER TYPE` is ever needed;
- `UNIQUE (document_id)` is replaced by the partial index `uq_imported_file_active_document`: one
  import *under way* per document. R13 lets an imported document that is not sealed receive other
  files at its end, so the same document may have several imports, one after the other.

What the database guards (the services of E7.3 do the same, first):
- `trg_a_imported_file_transition`: only the transitions of §6.3 (and `accepting`); `failed`,
  `accepted` and `rejected` are terminal, the row is frozen. The same table lives in
  `kimoko.modules.archiving.domain.imports`; a test compares them.
- `trg_imported_file_insert`: an import starts as `uploaded`, on a document that is not sealed
  (INV-10), with an original file of the organisation and of the role `import_original`.
- `trg_import_page_preview_consistency`: a preview is created while the import is `converting`,
  with files of the organisation of the roles `import_rendition` and `thumbnail`; its metadata
  (title, dates, sensitivity, `reviewed`) changes only in `awaiting_review` (API-10), and
  `created_page_id` is written once, only while `accepting` (R12).
- columns: the document, the original, its format, the creator and the dates of creation never
  change (`UPDATE` is granted by column); a `failed` import says why (`error_code`, never content);
  from the review on, the rendition, the page count and the conversion engine are known (R12).
- rights: `app_rw` reads, inserts and updates those columns. No `DELETE`: an import is a record.

Not here: the endpoints, the conversion and the audit operations (E7.2, E7.3). The buckets of the
renditions and previews are left to E7.2; here they belong to the organisation and have their role.
"""

# ruff: noqa: S608 - literal DDL, no input enters these statements
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e7_1_private_import"
down_revision: str | Sequence[str] | None = "e6_3a_private_block_derivative"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rls(table: str) -> tuple[str, ...]:
    # Text of `kimoko.core.migrations.enable_tenant_rls`, frozen here (DATABASE_DESIGN.md §4.2).
    return (
        f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON app.{table}"
        " USING (organization_id = app.current_org())"
        " WITH CHECK (organization_id = app.current_org())",
    )


def _function(name: str, body: str, declare: str = "") -> str:
    return f"""
    CREATE FUNCTION app.{name}() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    {declare}
    BEGIN{body}
    END
    $$
    """


def _raise(message: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{message}';"


UPGRADE = (
    """
    CREATE TYPE app.import_state AS ENUM ('uploaded', 'scanning', 'converting', 'awaiting_review',
      'accepting', 'accepted', 'rejected', 'failed')
    """,
    """
    CREATE TABLE app.imported_file (
      id                  uuid CONSTRAINT pk_imported_file PRIMARY KEY,
      organization_id     uuid NOT NULL CONSTRAINT fk_imported_file_organization_id
                            REFERENCES app.organization (id),
      document_id         uuid NOT NULL,
      original_file_id    uuid NOT NULL CONSTRAINT fk_imported_file_original_file_id
                            REFERENCES app.file_object (id),
      original_format     text NOT NULL,
      rendition_file_id   uuid CONSTRAINT fk_imported_file_rendition_file_id
                            REFERENCES app.file_object (id),
      conversion_engine   text,
      state               app.import_state NOT NULL DEFAULT 'uploaded',
      page_count          integer,
      unsourced_accepted  boolean NOT NULL DEFAULT false,
      error_code          text,
      accepted_by         uuid CONSTRAINT fk_imported_file_accepted_by REFERENCES app.app_user (id),
      accepted_at         timestamptz,
      created_at          timestamptz NOT NULL DEFAULT now(),
      created_by          uuid NOT NULL CONSTRAINT fk_imported_file_created_by
                            REFERENCES app.app_user (id),
      CONSTRAINT fk_imported_file_document FOREIGN KEY (document_id, organization_id)
        REFERENCES app.document (id, organization_id),
      CONSTRAINT uq_imported_file_id_org UNIQUE (id, organization_id),
      CONSTRAINT ck_imported_file_format CHECK (original_format <> ''),
      CONSTRAINT ck_imported_file_page_count CHECK (page_count IS NULL OR page_count >= 1),
      CONSTRAINT ck_imported_file_accepted CHECK ((state = 'accepted') = (accepted_at IS NOT NULL)),
      CONSTRAINT ck_imported_file_accepted_by CHECK ((accepted_at IS NULL) = (accepted_by IS NULL)),
      CONSTRAINT ck_imported_file_failed CHECK (state <> 'failed' OR error_code IS NOT NULL),
      CONSTRAINT ck_imported_file_converted CHECK (
        state NOT IN ('awaiting_review', 'accepting', 'accepted')
        OR (rendition_file_id IS NOT NULL AND conversion_engine IS NOT NULL
            AND page_count IS NOT NULL))
    )
    """,
    # R13: one import under way per document; ended imports pile up.
    "CREATE UNIQUE INDEX uq_imported_file_active_document ON app.imported_file (document_id)"
    " WHERE state IN ('uploaded', 'scanning', 'converting', 'awaiting_review', 'accepting')",
    "CREATE INDEX ix_imported_file_org_state ON app.imported_file (organization_id, state)",
    "CREATE INDEX ix_imported_file_document ON app.imported_file (document_id, organization_id)",
    "CREATE INDEX ix_imported_file_original_file_id ON app.imported_file (original_file_id)",
    "CREATE INDEX ix_imported_file_rendition_file_id ON app.imported_file (rendition_file_id)"
    " WHERE rendition_file_id IS NOT NULL",
    """
    CREATE TABLE app.import_page_preview (
      imported_file_id    uuid NOT NULL,
      organization_id     uuid NOT NULL CONSTRAINT fk_import_page_preview_organization_id
                            REFERENCES app.organization (id),
      page_index          integer NOT NULL,
      rendition_file_id   uuid NOT NULL CONSTRAINT fk_import_page_preview_rendition_file_id
                            REFERENCES app.file_object (id),
      preview_file_id     uuid NOT NULL CONSTRAINT fk_import_page_preview_preview_file_id
                            REFERENCES app.file_object (id),
      title               text,
      page_date_start     date,
      page_date_end       date,
      date_precision      app.date_precision NOT NULL DEFAULT 'undated',
      sensitivity         app.sensitivity_level NOT NULL DEFAULT 'none',
      reviewed            boolean NOT NULL DEFAULT false,
      created_page_id     uuid,
      CONSTRAINT pk_import_page_preview PRIMARY KEY (imported_file_id, page_index),
      CONSTRAINT fk_import_page_preview_import FOREIGN KEY (imported_file_id, organization_id)
        REFERENCES app.imported_file (id, organization_id),
      CONSTRAINT fk_import_page_preview_page FOREIGN KEY (created_page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT ck_import_page_preview_index CHECK (page_index >= 1),
      CONSTRAINT ck_import_page_preview_dates CHECK (
        page_date_end IS NULL OR page_date_start IS NULL OR page_date_end >= page_date_start),
      CONSTRAINT ck_import_page_preview_undated CHECK (
        date_precision <> 'undated' OR (page_date_start IS NULL AND page_date_end IS NULL))
    )
    """,
    "CREATE UNIQUE INDEX uq_import_page_preview_created_page ON app.import_page_preview"
    " (created_page_id) WHERE created_page_id IS NOT NULL",
    "CREATE INDEX ix_import_page_preview_rendition_file_id ON app.import_page_preview"
    " (rendition_file_id)",
    "CREATE INDEX ix_import_page_preview_preview_file_id ON app.import_page_preview"
    " (preview_file_id)",
    # --- triggers -----------------------------------------------------------------------------
    _function(
        "check_imported_file_insert",
        f"""
      IF NEW.state <> 'uploaded' THEN {_raise("import_transition_invalid")} END IF;
      IF NOT EXISTS (SELECT 1 FROM app.document d
                      WHERE d.id = NEW.document_id AND d.organization_id = NEW.organization_id
                        AND d.sealed_at IS NULL) THEN
        {_raise("import_document_invalid")}
      END IF;
      IF NOT EXISTS (SELECT 1 FROM app.file_object f
                      WHERE f.id = NEW.original_file_id AND f.organization_id = NEW.organization_id
                        AND f.role = 'import_original') THEN
        {_raise("import_file_invalid")}
      END IF;
      RETURN NULL;""",
    ),
    "CREATE TRIGGER trg_imported_file_insert AFTER INSERT ON app.imported_file"
    " FOR EACH ROW EXECUTE FUNCTION app.check_imported_file_insert()",
    _function(
        "check_imported_file_transition",
        f"""
      IF OLD.state IN ('accepted', 'rejected', 'failed') THEN
        {_raise("import_terminal")}
      END IF;
      IF NEW.state <> OLD.state AND NOT (
           (OLD.state = 'uploaded' AND NEW.state = 'scanning')
        OR (OLD.state = 'scanning' AND NEW.state IN ('converting', 'failed'))
        OR (OLD.state = 'converting' AND NEW.state IN ('awaiting_review', 'failed'))
        OR (OLD.state = 'awaiting_review' AND NEW.state IN ('accepting', 'rejected'))
        OR (OLD.state = 'accepting' AND NEW.state IN ('accepted', 'failed'))) THEN
        {_raise("import_transition_invalid")}
      END IF;
      IF NEW.rendition_file_id IS DISTINCT FROM OLD.rendition_file_id
         AND NOT EXISTS (SELECT 1 FROM app.file_object f
                          WHERE f.id = NEW.rendition_file_id
                            AND f.organization_id = NEW.organization_id
                            AND f.role = 'import_rendition') THEN
        {_raise("import_file_invalid")}
      END IF;
      RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_a_imported_file_transition BEFORE UPDATE ON app.imported_file"
    " FOR EACH ROW EXECUTE FUNCTION app.check_imported_file_transition()",
    _function(
        "check_import_page_preview",
        f"""
      SELECT i.state INTO import_state FROM app.imported_file i
       WHERE i.id = NEW.imported_file_id AND i.organization_id = NEW.organization_id;
      IF TG_OP = 'INSERT' THEN
        IF import_state IS DISTINCT FROM 'converting' THEN
          {_raise("import_not_convertible")}
        END IF;
        IF NOT EXISTS (SELECT 1 FROM app.file_object f
                        WHERE f.id = NEW.rendition_file_id
                          AND f.organization_id = NEW.organization_id
                          AND f.role = 'import_rendition')
           OR NOT EXISTS (SELECT 1 FROM app.file_object f
                           WHERE f.id = NEW.preview_file_id
                             AND f.organization_id = NEW.organization_id
                             AND f.role = 'thumbnail') THEN
          {_raise("import_file_invalid")}
        END IF;
        IF NEW.created_page_id IS NOT NULL THEN {_raise("import_not_reviewable")} END IF;
        RETURN NULL;
      END IF;
      IF NEW.rendition_file_id <> OLD.rendition_file_id
         OR NEW.preview_file_id <> OLD.preview_file_id THEN
        {_raise("import_file_invalid")}
      END IF;
      IF (NEW.title, NEW.page_date_start, NEW.page_date_end, NEW.date_precision,
          NEW.sensitivity, NEW.reviewed)
         IS DISTINCT FROM (OLD.title, OLD.page_date_start, OLD.page_date_end,
          OLD.date_precision, OLD.sensitivity, OLD.reviewed)
         AND import_state IS DISTINCT FROM 'awaiting_review' THEN
        {_raise("import_not_reviewable")}
      END IF;
      IF NEW.created_page_id IS DISTINCT FROM OLD.created_page_id
         AND (OLD.created_page_id IS NOT NULL OR import_state IS DISTINCT FROM 'accepting') THEN
        {_raise("import_not_reviewable")}
      END IF;
      RETURN NULL;""",
        "DECLARE import_state app.import_state;",
    ),
    # AFTER: the policy of the table (WITH CHECK) answers first, as for `block_derivative`.
    "CREATE TRIGGER trg_import_page_preview_consistency"
    " AFTER INSERT OR UPDATE ON app.import_page_preview"
    " FOR EACH ROW EXECUTE FUNCTION app.check_import_page_preview()",
    # --- RLS and rights -----------------------------------------------------------------------
    *_rls("imported_file"),
    *_rls("import_page_preview"),
    "REVOKE ALL ON app.imported_file, app.import_page_preview FROM PUBLIC",
    "GRANT SELECT, INSERT ON app.imported_file, app.import_page_preview TO app_rw",
    "GRANT UPDATE (state, rendition_file_id, conversion_engine, page_count, unsourced_accepted,"
    " error_code, accepted_by, accepted_at) ON app.imported_file TO app_rw",
    "GRANT UPDATE (title, page_date_start, page_date_end, date_precision, sensitivity, reviewed,"
    " created_page_id) ON app.import_page_preview TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.import_page_preview",
    "DROP TABLE app.imported_file",
    "DROP FUNCTION app.check_import_page_preview()",
    "DROP FUNCTION app.check_imported_file_transition()",
    "DROP FUNCTION app.check_imported_file_insert()",
    "DROP TYPE app.import_state",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
