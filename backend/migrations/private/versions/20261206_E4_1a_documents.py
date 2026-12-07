"""E4.1a documents, pages and blocks in construction: `document`, `document_member`, `page`, `block`.

Revision ID: e4_1a_private_documents
Revises: e3_6_private_fixity_check
Create Date: 2026-12-06

DATABASE_DESIGN.md §8, §14. Phase 1 holds drafts in these tables; archiving (E5) adds the
immutability triggers of `page`, `block` and `block_source` (`trg_a_page_immutable`, ...) and the
derived document state (`trg_document_state`), sealing (E8) `trg_document_sealed`.

Added to the reference DDL:
- composite keys `(id, organization_id)` and composite foreign keys, so a page, a block or a
  member can never point at a row of another organisation (foreign key checks bypass RLS);
- named constraints and the indexes of foreign keys;
- the enums of this migration only (`consent_*`, `source`... arrive with E4.1b).
Self-contained on purpose: a migration never imports code that may change after it.

Triggers (stable codes, `P0001`), the ones due before archiving:
- `trg_a_page_insert_position`: a new page is a draft without number, in a non-sealed document
  (INV-10, R7); the document's organisation is the composite foreign key's job, so that a row of
  another organisation is refused by RLS and not by this trigger;
- `trg_page_erratum_target`: an erratum corrects an archived page of the same document (DOM-03);
- `trg_document_next_number`: the counter only grows, by one (INV-2);
- `trg_document_slug_stable`: no slug change once a page is archived (DOM-01);
- `trg_document_continuation_org`: a continuation stays in the organisation (DOM-02, H-10);
- `trg_block_file_clean`: a block only carries a `clean` file of its organisation (INV-11 spirit).
"""

# ruff: noqa: E501, S608 - literal DDL, no input enters these statements
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e4_1a_private_documents"
down_revision: str | Sequence[str] | None = "e3_6_private_fixity_check"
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


def _touch(table: str) -> str:
    return (
        f"CREATE TRIGGER trg_z_touch_updated_at BEFORE UPDATE ON app.{table}"
        " FOR EACH ROW EXECUTE FUNCTION app.touch_updated_at()"
    )


def _function(name: str, body: str) -> str:
    return (
        f"CREATE FUNCTION app.{name}() RETURNS trigger\n"
        "  LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$\n"
        f"BEGIN\n{body}\nEND\n$$"
    )


def _raise(code: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{code}';"


UPGRADE = (
    "CREATE TYPE app.document_state AS ENUM ('in_construction', 'archived', 'sealed')",
    "CREATE TYPE app.document_origin AS ENUM ('direct', 'import')",
    "CREATE TYPE app.page_state AS ENUM ('draft', 'archived', 'withdrawn')",
    "CREATE TYPE app.date_precision AS ENUM ('day', 'month', 'year', 'decade', 'undated')",
    "CREATE TYPE app.block_type AS ENUM ('text', 'image', 'pdf', 'audio')",
    "CREATE TYPE app.content_status AS ENUM ('documented_fact', 'interpretation', 'hypothesis',"
    " 'emerging_idea', 'experimental_result')",
    "CREATE TYPE app.content_origin AS ENUM ('human', 'ai', 'human_ai')",
    "CREATE TYPE app.validation_level AS ENUM ('proposed', 'under_review', 'validated',"
    " 'contested', 'rejected')",
    "CREATE TYPE app.sensitivity_level AS ENUM ('none', 'personal_data', 'identifiable_person',"
    " 'community_knowledge', 'restricted', 'sacred')",
    # --- document ---------------------------------------------------------------------------
    """
    CREATE TABLE app.document (
      id                     uuid CONSTRAINT pk_document PRIMARY KEY,
      organization_id        uuid NOT NULL CONSTRAINT fk_document_organization_id
                               REFERENCES app.organization (id),
      slug                   text NOT NULL,
      title                  text NOT NULL,
      description            text,
      author_id              uuid NOT NULL CONSTRAINT fk_document_author_id
                               REFERENCES app.app_user (id),
      is_institutional       boolean NOT NULL DEFAULT false,
      origin                 app.document_origin NOT NULL,
      state                  app.document_state NOT NULL DEFAULT 'in_construction',
      internal_visibility    text NOT NULL DEFAULT 'org',
      language               text NOT NULL DEFAULT 'fr',
      category               text,
      doc_type               text,
      continues_document_id  uuid,
      next_page_number       integer NOT NULL DEFAULT 1,
      sealed_at              timestamptz,
      sealed_by              uuid CONSTRAINT fk_document_sealed_by REFERENCES app.app_user (id),
      created_at             timestamptz NOT NULL DEFAULT now(),
      created_by             uuid NOT NULL CONSTRAINT fk_document_created_by
                               REFERENCES app.app_user (id),
      updated_at             timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT uq_document_org_slug UNIQUE (organization_id, slug),
      CONSTRAINT uq_document_id_org UNIQUE (id, organization_id),
      CONSTRAINT fk_document_continues FOREIGN KEY (continues_document_id, organization_id)
        REFERENCES app.document (id, organization_id),
      CONSTRAINT ck_document_slug CHECK (slug ~ '^[a-z0-9-]{2,96}$'),
      CONSTRAINT ck_document_title CHECK (length(title) BETWEEN 1 AND 500),
      CONSTRAINT ck_document_visibility CHECK (internal_visibility IN ('org', 'restricted')),
      CONSTRAINT ck_document_next_page_number CHECK (next_page_number >= 1),
      CONSTRAINT ck_document_sealed CHECK ((state = 'sealed') = (sealed_at IS NOT NULL)),
      CONSTRAINT ck_document_sealed_by CHECK ((sealed_at IS NULL) = (sealed_by IS NULL)),
      CONSTRAINT ck_document_not_self_continuation
        CHECK (continues_document_id IS DISTINCT FROM id)
    )
    """,
    "CREATE INDEX ix_document_org_author ON app.document (organization_id, author_id)",
    "CREATE INDEX ix_document_org_state ON app.document (organization_id, state)",
    "CREATE INDEX ix_document_author_id ON app.document (author_id)",
    "CREATE INDEX ix_document_continues ON app.document (continues_document_id)"
    " WHERE continues_document_id IS NOT NULL",
    # --- document_member (guest contributors, H-08) -----------------------------------------
    """
    CREATE TABLE app.document_member (
      document_id      uuid NOT NULL,
      organization_id  uuid NOT NULL CONSTRAINT fk_document_member_organization_id
                         REFERENCES app.organization (id),
      user_id          uuid NOT NULL CONSTRAINT fk_document_member_user_id
                         REFERENCES app.app_user (id),
      role_code        text NOT NULL CONSTRAINT fk_document_member_role_code
                         REFERENCES app.role (code),
      invited_by       uuid NOT NULL CONSTRAINT fk_document_member_invited_by
                         REFERENCES app.app_user (id),
      invited_at       timestamptz NOT NULL DEFAULT now(),
      revoked_at       timestamptz,
      CONSTRAINT pk_document_member PRIMARY KEY (document_id, user_id),
      CONSTRAINT fk_document_member_document FOREIGN KEY (document_id, organization_id)
        REFERENCES app.document (id, organization_id),
      CONSTRAINT ck_document_member_role CHECK (role_code = 'guest_contributor')
    )
    """,
    "CREATE INDEX ix_document_member_org_user ON app.document_member (organization_id, user_id)",
    "CREATE INDEX ix_document_member_invited_by ON app.document_member (invited_by)",
    # --- page ---------------------------------------------------------------------------------
    """
    CREATE TABLE app.page (
      id                  uuid CONSTRAINT pk_page PRIMARY KEY,
      organization_id     uuid NOT NULL CONSTRAINT fk_page_organization_id
                            REFERENCES app.organization (id),
      document_id         uuid NOT NULL,
      state               app.page_state NOT NULL DEFAULT 'draft',
      number              integer,
      draft_position      integer,
      title               text NOT NULL DEFAULT '',
      section_label       text,
      page_date_start     date,
      page_date_end       date,
      date_precision      app.date_precision NOT NULL DEFAULT 'undated',
      author_label        text,
      unsourced_accepted  boolean NOT NULL DEFAULT false,
      corrects_page_id    uuid,
      archival_file_id    uuid CONSTRAINT fk_page_archival_file_id
                            REFERENCES app.file_object (id),
      draft_hash          char(64),
      sealed_hash         char(64),
      archived_at         timestamptz,
      archived_by         uuid CONSTRAINT fk_page_archived_by REFERENCES app.app_user (id),
      created_at          timestamptz NOT NULL DEFAULT now(),
      created_by          uuid NOT NULL CONSTRAINT fk_page_created_by
                            REFERENCES app.app_user (id),
      updated_at          timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT fk_page_document FOREIGN KEY (document_id, organization_id)
        REFERENCES app.document (id, organization_id),
      CONSTRAINT fk_page_corrects FOREIGN KEY (corrects_page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT uq_page_id_org UNIQUE (id, organization_id),
      CONSTRAINT uq_page_document_number UNIQUE (document_id, number),
      CONSTRAINT ck_page_number CHECK (number >= 1),
      CONSTRAINT ck_page_number_iff_not_draft CHECK ((state = 'draft') = (number IS NULL)),
      CONSTRAINT ck_page_draft_position CHECK ((state = 'draft') = (draft_position IS NOT NULL)),
      CONSTRAINT ck_page_sealed_fields CHECK (
        state = 'draft' OR (sealed_hash IS NOT NULL AND archived_at IS NOT NULL
                            AND archived_by IS NOT NULL AND archival_file_id IS NOT NULL)),
      CONSTRAINT ck_page_dates CHECK (
        page_date_end IS NULL OR page_date_start IS NULL OR page_date_end >= page_date_start),
      CONSTRAINT ck_page_undated CHECK (
        date_precision <> 'undated' OR (page_date_start IS NULL AND page_date_end IS NULL)),
      CONSTRAINT ck_page_not_self_erratum CHECK (corrects_page_id IS DISTINCT FROM id),
      CONSTRAINT ck_page_draft_hash CHECK (draft_hash IS NULL OR draft_hash ~ '^[0-9a-f]{64}$'),
      CONSTRAINT ck_page_sealed_hash CHECK (sealed_hash IS NULL OR sealed_hash ~ '^[0-9a-f]{64}$')
    )
    """,
    "CREATE UNIQUE INDEX uq_page_document_draft_position ON app.page (document_id, draft_position)"
    " WHERE state = 'draft'",
    "CREATE INDEX ix_page_org_doc_number ON app.page (organization_id, document_id, number)",
    "CREATE INDEX ix_page_org_dates ON app.page (organization_id, page_date_start)"
    " WHERE state = 'archived'",
    "CREATE INDEX ix_page_corrects ON app.page (corrects_page_id) WHERE corrects_page_id IS NOT NULL",
    "CREATE INDEX ix_page_archival_file_id ON app.page (archival_file_id)"
    " WHERE archival_file_id IS NOT NULL",
    "CREATE INDEX ix_page_created_by ON app.page (created_by)",
    # --- block --------------------------------------------------------------------------------
    """
    CREATE TABLE app.block (
      id                        uuid CONSTRAINT pk_block PRIMARY KEY,
      organization_id           uuid NOT NULL CONSTRAINT fk_block_organization_id
                                  REFERENCES app.organization (id),
      page_id                   uuid NOT NULL,
      position                  integer NOT NULL,
      type                      app.block_type NOT NULL,
      text_content              jsonb,
      text_plain                text,
      file_id                   uuid CONSTRAINT fk_block_file_id REFERENCES app.file_object (id),
      caption                   text,
      language                  text NOT NULL DEFAULT 'fr',
      status                    app.content_status NOT NULL DEFAULT 'documented_fact',
      origin                    app.content_origin NOT NULL DEFAULT 'human',
      validation_level          app.validation_level NOT NULL DEFAULT 'proposed',
      validated_by              uuid CONSTRAINT fk_block_validated_by REFERENCES app.app_user (id),
      validated_at              timestamptz,
      sensitivity               app.sensitivity_level NOT NULL DEFAULT 'none',
      sacred_archive_requested  boolean NOT NULL DEFAULT false,
      created_at                timestamptz NOT NULL DEFAULT now(),
      updated_at                timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT fk_block_page FOREIGN KEY (page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT uq_block_id_org UNIQUE (id, organization_id),
      CONSTRAINT uq_block_page_position UNIQUE (page_id, position)
        DEFERRABLE INITIALLY DEFERRED,
      CONSTRAINT ck_block_position CHECK (position >= 1),
      CONSTRAINT ck_block_text CHECK ((type = 'text') = (text_content IS NOT NULL)),
      CONSTRAINT ck_block_file CHECK ((type <> 'text') = (file_id IS NOT NULL)),
      CONSTRAINT ck_block_ai_not_self_validated
        CHECK (NOT (origin = 'ai' AND validation_level = 'validated' AND validated_by IS NULL)),
      CONSTRAINT ck_block_validated_fields
        CHECK (validation_level NOT IN ('validated', 'rejected') OR validated_by IS NOT NULL),
      CONSTRAINT ck_block_sacred_request CHECK (sensitivity = 'sacred' OR NOT sacred_archive_requested)
    )
    """,
    "CREATE INDEX ix_block_org_page ON app.block (organization_id, page_id, position)",
    "CREATE INDEX ix_block_text_trgm ON app.block USING gin (text_plain gin_trgm_ops)",
    "CREATE INDEX ix_block_file_id ON app.block (file_id) WHERE file_id IS NOT NULL",
    "CREATE INDEX ix_block_validated_by ON app.block (validated_by) WHERE validated_by IS NOT NULL",
    # --- triggers -----------------------------------------------------------------------------
    _function(
        "check_page_insert",
        f"""
  IF NEW.state <> 'draft' OR NEW.number IS NOT NULL THEN {_raise("page_insert_invalid")} END IF;
  IF EXISTS (SELECT 1 FROM app.document d
              WHERE d.id = NEW.document_id AND d.sealed_at IS NOT NULL) THEN
    {_raise("document_sealed")}
  END IF;
  RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_a_page_insert_position BEFORE INSERT ON app.page"
    " FOR EACH ROW EXECUTE FUNCTION app.check_page_insert()",
    _function(
        "check_page_erratum_target",
        f"""
  IF NEW.corrects_page_id IS NOT NULL AND NOT EXISTS (
       SELECT 1 FROM app.page p
        WHERE p.id = NEW.corrects_page_id AND p.state = 'archived'
          AND p.document_id = NEW.document_id) THEN
    {_raise("erratum_target_invalid")}
  END IF;
  RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_page_erratum_target BEFORE INSERT OR UPDATE OF corrects_page_id"
    " ON app.page FOR EACH ROW EXECUTE FUNCTION app.check_page_erratum_target()",
    _function(
        "check_document_next_number",
        f"""
  IF NEW.next_page_number <> OLD.next_page_number + 1 THEN {_raise("page_number_invalid")} END IF;
  RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_document_next_number BEFORE UPDATE ON app.document"
    " FOR EACH ROW WHEN (NEW.next_page_number IS DISTINCT FROM OLD.next_page_number)"
    " EXECUTE FUNCTION app.check_document_next_number()",
    _function(
        "check_document_slug_stable",
        f"""
  IF EXISTS (SELECT 1 FROM app.page p WHERE p.document_id = OLD.id AND p.state <> 'draft') THEN
    {_raise("slug_frozen")}
  END IF;
  RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_document_slug_stable BEFORE UPDATE OF slug ON app.document"
    " FOR EACH ROW WHEN (NEW.slug IS DISTINCT FROM OLD.slug)"
    " EXECUTE FUNCTION app.check_document_slug_stable()",
    _function(
        "check_document_continuation",
        f"""
  IF NEW.continues_document_id IS NOT NULL AND NOT EXISTS (
       SELECT 1 FROM app.document d
        WHERE d.id = NEW.continues_document_id AND d.organization_id = NEW.organization_id) THEN
    {_raise("continuation_invalid")}
  END IF;
  RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_document_continuation_org BEFORE INSERT OR UPDATE OF continues_document_id"
    " ON app.document FOR EACH ROW EXECUTE FUNCTION app.check_document_continuation()",
    _function(
        "check_block_file_clean",
        f"""
  IF NEW.file_id IS NOT NULL AND NOT EXISTS (
       SELECT 1 FROM app.file_object f
        WHERE f.id = NEW.file_id AND f.organization_id = NEW.organization_id
          AND f.scan_state = 'clean') THEN
    {_raise("file_not_clean")}
  END IF;
  RETURN NEW;""",
    ),
    "CREATE TRIGGER trg_block_file_clean BEFORE INSERT OR UPDATE OF file_id ON app.block"
    " FOR EACH ROW EXECUTE FUNCTION app.check_block_file_clean()",
    _touch("document"),
    _touch("page"),
    _touch("block"),
    # --- rights -------------------------------------------------------------------------------
    *_rls("document"),
    *_rls("document_member"),
    *_rls("page"),
    *_rls("block"),
    "REVOKE ALL ON app.document, app.document_member, app.page, app.block FROM PUBLIC",
    "GRANT SELECT, INSERT, UPDATE ON app.document, app.document_member TO app_rw",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON app.page, app.block TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.block",
    "DROP TABLE app.page",
    "DROP TABLE app.document_member",
    "DROP TABLE app.document",
    "DROP FUNCTION app.check_block_file_clean()",
    "DROP FUNCTION app.check_document_continuation()",
    "DROP FUNCTION app.check_document_slug_stable()",
    "DROP FUNCTION app.check_document_next_number()",
    "DROP FUNCTION app.check_page_erratum_target()",
    "DROP FUNCTION app.check_page_insert()",
    "DROP TYPE app.sensitivity_level",
    "DROP TYPE app.validation_level",
    "DROP TYPE app.content_origin",
    "DROP TYPE app.content_status",
    "DROP TYPE app.block_type",
    "DROP TYPE app.date_precision",
    "DROP TYPE app.page_state",
    "DROP TYPE app.document_origin",
    "DROP TYPE app.document_state",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
