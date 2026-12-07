"""E4.1b provenance: sources, block links, status changes, consents, validation rules.

Revision ID: e4_1b_private_provenance
Revises: e4_1a_private_documents
Create Date: 2026-12-06

DATABASE_DESIGN.md §9, §14, §18.1. Reference data (`source_type`, `validation_transition_rule`) is
global and read-only for `app_rw` (§4.3): it only changes by a new migration. The initial
transitions are DOM-08 (DOMAIN_MODEL.md §6.6, H-01); the `validator` rows come with phase 2.

Added to the reference DDL: composite keys and foreign keys keeping every row in its organisation
(`block_source`, `source`, `consent`), named constraints, foreign-key indexes. `status_change` is
append-only for everyone, the owner included (`app.refuse_append_only`, R19). A consent is never
modified, only revoked once (`trg_consent_immutable`, grant on `revoked_at`/`revoked_by` only).
`trg_source_archived_page` (INV-7): a source points to an archived page only. No page is archived
before E5, so that path is exercised by tests that archive through the owner.
Self-contained on purpose: a migration never imports code that may change after it.
"""

# ruff: noqa: S608 - literal DDL, no input enters these statements
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e4_1b_private_provenance"
down_revision: str | Sequence[str] | None = "e4_1a_private_documents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SOURCE_TYPES = (
    ("peer_reviewed", "Publication évaluée par des pairs", 1),
    ("institutional", "Document institutionnel", 2),
    ("book", "Ouvrage", 3),
    ("technical_report", "Rapport technique", 4),
    ("testimony", "Témoignage", 5),
    ("oral_source", "Source orale", 6),
    ("personal_document", "Document personnel", 7),
)
# DOM-08: (from, to, required role). `author` only on his own documents (checked by the service).
TRANSITIONS = (
    ("proposed", "under_review", "author"),
    ("proposed", "under_review", "archivist"),
    ("under_review", "validated", "archivist"),
    ("under_review", "rejected", "archivist"),
    ("validated", "contested", "archivist"),
    ("contested", "validated", "archivist"),
    ("contested", "rejected", "archivist"),
    ("rejected", "under_review", "archivist"),
)


def _rls(table: str) -> tuple[str, ...]:
    return (
        f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON app.{table}"
        " USING (organization_id = app.current_org())"
        " WITH CHECK (organization_id = app.current_org())",
    )


def _function(name: str, body: str) -> str:
    return (
        f"CREATE FUNCTION app.{name}() RETURNS trigger\n"
        "  LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$\n"
        f"BEGIN\n{body}\nEND\n$$"
    )


def _raise(code: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{code}';"


def _values(rows: Sequence[Sequence[object]]) -> str:
    return ", ".join(
        "(" + ", ".join(f"'{v}'" if isinstance(v, str) else str(v) for v in row) + ")"
        for row in rows
    )


UPGRADE = (
    "CREATE TYPE app.consent_type AS ENUM ('image_rights', 'personal_data', 'community_fpic',"
    " 'author_rights', 'other')",
    "CREATE TYPE app.consent_scope AS ENUM ('archive_only', 'archive_and_publish',"
    " 'educational_use')",
    # --- reference ----------------------------------------------------------------------------
    """
    CREATE TABLE app.source_type (
      code        text CONSTRAINT pk_source_type PRIMARY KEY,
      label_fr    text NOT NULL,
      sort_order  smallint NOT NULL
    )
    """,
    "INSERT INTO app.source_type (code, label_fr, sort_order) VALUES " + _values(SOURCE_TYPES),
    """
    CREATE TABLE app.validation_transition_rule (
      from_level       app.validation_level NOT NULL,
      to_level         app.validation_level NOT NULL,
      required_role    text NOT NULL CONSTRAINT fk_validation_transition_role
                         REFERENCES app.role (code),
      requires_source  boolean NOT NULL DEFAULT false,
      CONSTRAINT pk_validation_transition_rule PRIMARY KEY (from_level, to_level, required_role),
      CONSTRAINT ck_transition_distinct CHECK (from_level <> to_level)
    )
    """,
    "INSERT INTO app.validation_transition_rule (from_level, to_level, required_role) VALUES "
    + ", ".join(
        f"('{a}'::app.validation_level, '{b}'::app.validation_level, '{r}')"
        for a, b, r in TRANSITIONS
    ),
    # --- source -------------------------------------------------------------------------------
    """
    CREATE TABLE app.source (
      id                   uuid CONSTRAINT pk_source PRIMARY KEY,
      organization_id      uuid NOT NULL CONSTRAINT fk_source_organization_id
                             REFERENCES app.organization (id),
      source_type_code     text NOT NULL CONSTRAINT fk_source_source_type_code
                             REFERENCES app.source_type (code),
      type_confirmed_by    uuid CONSTRAINT fk_source_type_confirmed_by
                             REFERENCES app.app_user (id),
      type_confirmed_at    timestamptz,
      reference_text       text NOT NULL,
      csl_json             jsonb,
      url                  text,
      archived_page_id     uuid,
      passage_locator      jsonb,
      author_identified    boolean,
      date_known           boolean,
      corroboration_count  integer NOT NULL DEFAULT 0,
      contradiction_count  integer NOT NULL DEFAULT 0,
      created_at           timestamptz NOT NULL DEFAULT now(),
      created_by           uuid NOT NULL CONSTRAINT fk_source_created_by
                             REFERENCES app.app_user (id),
      CONSTRAINT uq_source_id_org UNIQUE (id, organization_id),
      CONSTRAINT fk_source_archived_page FOREIGN KEY (archived_page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT ck_source_reference CHECK (length(reference_text) BETWEEN 1 AND 4000),
      CONSTRAINT ck_source_confirmation CHECK (
        (type_confirmed_by IS NULL) = (type_confirmed_at IS NULL)),
      CONSTRAINT ck_source_url CHECK (url IS NULL OR url ~ '^https?://'),
      CONSTRAINT ck_source_counts CHECK (corroboration_count >= 0 AND contradiction_count >= 0)
    )
    """,
    "CREATE INDEX ix_source_org_archived_page ON app.source (organization_id, archived_page_id)"
    " WHERE archived_page_id IS NOT NULL",
    "CREATE INDEX ix_source_source_type_code ON app.source (source_type_code)",
    "CREATE INDEX ix_source_created_by ON app.source (created_by)",
    "CREATE INDEX ix_source_type_confirmed_by ON app.source (type_confirmed_by)"
    " WHERE type_confirmed_by IS NOT NULL",
    _function(
        "check_source_archived_page",
        f"""
  IF NEW.archived_page_id IS NOT NULL AND NOT EXISTS (
       SELECT 1 FROM app.page p WHERE p.id = NEW.archived_page_id AND p.state = 'archived') THEN
    {_raise("source_page_not_archived")}
  END IF;
  RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_source_archived_page BEFORE INSERT OR UPDATE OF archived_page_id"
    " ON app.source FOR EACH ROW EXECUTE FUNCTION app.check_source_archived_page()",
    # --- block_source -------------------------------------------------------------------------
    """
    CREATE TABLE app.block_source (
      block_id         uuid NOT NULL,
      source_id        uuid NOT NULL,
      organization_id  uuid NOT NULL CONSTRAINT fk_block_source_organization_id
                         REFERENCES app.organization (id),
      locator          text,
      CONSTRAINT pk_block_source PRIMARY KEY (block_id, source_id),
      CONSTRAINT fk_block_source_block FOREIGN KEY (block_id, organization_id)
        REFERENCES app.block (id, organization_id),
      CONSTRAINT fk_block_source_source FOREIGN KEY (source_id, organization_id)
        REFERENCES app.source (id, organization_id)
    )
    """,
    "CREATE INDEX ix_block_source_source ON app.block_source (source_id)",
    "CREATE INDEX ix_block_source_org ON app.block_source (organization_id)",
    # --- status_change (R19) ------------------------------------------------------------------
    """
    CREATE TABLE app.status_change (
      id               uuid CONSTRAINT pk_status_change PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_status_change_organization_id
                         REFERENCES app.organization (id),
      object_type      text NOT NULL,
      object_id        uuid NOT NULL,
      field            text NOT NULL,
      old_value        text,
      new_value        text NOT NULL,
      reason           text NOT NULL,
      changed_by       uuid NOT NULL CONSTRAINT fk_status_change_changed_by
                         REFERENCES app.app_user (id),
      changed_at       timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT ck_status_change_field CHECK (
        field IN ('status', 'validation_level', 'origin')),
      CONSTRAINT ck_status_change_reason CHECK (length(reason) >= 3)
    )
    """,
    "CREATE INDEX ix_status_change_obj ON app.status_change"
    " (organization_id, object_type, object_id, changed_at)",
    "CREATE INDEX ix_status_change_changed_by ON app.status_change (changed_by)",
    "CREATE TRIGGER trg_a_append_only BEFORE UPDATE OR DELETE ON app.status_change"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_append_only()",
    "CREATE TRIGGER trg_a_append_only_truncate BEFORE TRUNCATE ON app.status_change"
    " FOR EACH STATEMENT EXECUTE FUNCTION app.refuse_append_only()",
    # --- consent ------------------------------------------------------------------------------
    """
    CREATE TABLE app.consent (
      id                    uuid CONSTRAINT pk_consent PRIMARY KEY,
      organization_id       uuid NOT NULL CONSTRAINT fk_consent_organization_id
                              REFERENCES app.organization (id),
      page_id               uuid,
      block_id              uuid,
      subject_kind          text NOT NULL,
      subject_label_enc     bytea NOT NULL,
      consent_type          app.consent_type NOT NULL,
      scope                 app.consent_scope NOT NULL,
      proof_file_id         uuid CONSTRAINT fk_consent_proof_file_id
                              REFERENCES app.file_object (id),
      declared_by           uuid NOT NULL CONSTRAINT fk_consent_declared_by
                              REFERENCES app.app_user (id),
      given_at              date,
      expires_at            date,
      revoked_at            timestamptz,
      revoked_by            uuid CONSTRAINT fk_consent_revoked_by REFERENCES app.app_user (id),
      local_contexts_label  text,
      created_at            timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT fk_consent_page FOREIGN KEY (page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT fk_consent_block FOREIGN KEY (block_id, organization_id)
        REFERENCES app.block (id, organization_id),
      CONSTRAINT ck_consent_subject_kind CHECK (subject_kind IN ('person', 'community')),
      CONSTRAINT ck_consent_target CHECK (page_id IS NOT NULL OR block_id IS NOT NULL),
      CONSTRAINT ck_consent_fpic_proof CHECK (
        consent_type <> 'community_fpic' OR proof_file_id IS NOT NULL),
      CONSTRAINT ck_consent_community_kind CHECK (
        consent_type <> 'community_fpic' OR subject_kind = 'community'),
      CONSTRAINT ck_consent_revocation CHECK ((revoked_at IS NULL) = (revoked_by IS NULL)),
      CONSTRAINT ck_consent_dates CHECK (
        expires_at IS NULL OR given_at IS NULL OR expires_at >= given_at)
    )
    """,
    "CREATE INDEX ix_consent_org_page ON app.consent (organization_id, page_id)"
    " WHERE page_id IS NOT NULL",
    "CREATE INDEX ix_consent_org_block ON app.consent (organization_id, block_id)"
    " WHERE block_id IS NOT NULL",
    "CREATE INDEX ix_consent_proof_file_id ON app.consent (proof_file_id)"
    " WHERE proof_file_id IS NOT NULL",
    "CREATE INDEX ix_consent_declared_by ON app.consent (declared_by)",
    _function(
        "check_consent_immutable",
        f"""
  IF TG_OP = 'DELETE' THEN {_raise("consent_immutable")} END IF;
  IF OLD.revoked_at IS NOT NULL
     OR (to_jsonb(NEW) - 'revoked_at' - 'revoked_by') IS DISTINCT FROM
        (to_jsonb(OLD) - 'revoked_at' - 'revoked_by') THEN
    {_raise("consent_immutable")}
  END IF;
  RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_a_consent_immutable BEFORE UPDATE OR DELETE ON app.consent"
    " FOR EACH ROW EXECUTE FUNCTION app.check_consent_immutable()",
    # --- rights -------------------------------------------------------------------------------
    *_rls("source"),
    *_rls("block_source"),
    *_rls("status_change"),
    *_rls("consent"),
    "REVOKE ALL ON app.source_type, app.validation_transition_rule, app.source, app.block_source,"
    " app.status_change, app.consent FROM PUBLIC",
    "GRANT SELECT ON app.source_type, app.validation_transition_rule TO app_rw",
    "GRANT SELECT, INSERT, UPDATE ON app.source TO app_rw",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON app.block_source TO app_rw",
    "GRANT SELECT, INSERT ON app.status_change TO app_rw",
    "GRANT SELECT, INSERT ON app.consent TO app_rw",
    "GRANT UPDATE (revoked_at, revoked_by) ON app.consent TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.consent",
    "DROP TABLE app.status_change",
    "DROP TABLE app.block_source",
    "DROP TABLE app.source",
    "DROP TABLE app.validation_transition_rule",
    "DROP TABLE app.source_type",
    "DROP FUNCTION app.check_consent_immutable()",
    "DROP FUNCTION app.check_source_archived_page()",
    "DROP TYPE app.consent_scope",
    "DROP TYPE app.consent_type",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
