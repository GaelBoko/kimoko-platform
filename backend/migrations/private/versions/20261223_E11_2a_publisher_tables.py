"""E11.2a tables of the publisher in the private base: publications, pages, copies, history.

Revision ID: e11_2a_private_publisher
Revises: e10_4_private_policy_guard
Create Date: 2026-12-23

DATABASE_DESIGN.md §12, §15 (`trg_publication_page_number`, `trg_a_append_only`), §3.2; DOMAIN_MODEL
R6, R16, R17; DB-18; INV-3; H-23. ADR 0067.

- Type `publication_state` (a publication in force: `published`, `suspended`, `withdrawn`,
  `expired`). The state is moved by the service (E11.3, E12); no transition trigger.
- Tables as in the reference DDL; every reference to a table of the organisation is a composite
  foreign key `(id, organization_id)`. RLS `tenant_isolation` on the four tables.
- `trg_publication_page_number`: the source page is archived, of the publication's document, and
  `public_number` is its number (R6: the public citation is the private one, H-18).
- `publication_history` is append-only for everyone, the owner included (R17, `trg_a_append_only`).
- Rights of `app_rw` (ADR 0067, narrower than §3.2): read and insert everywhere; update only the
  end of life of a row (`publication.state`, `ended_at`; `publication_page.withdrawn_at`;
  `public_representation.deleted_at`). No `DELETE`: history and hashes are kept (H-23).
"""

# ruff: noqa: S608 - literal DDL, no input enters these statements
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e11_2a_private_publisher"
down_revision: str | Sequence[str] | None = "e10_4_private_policy_guard"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("publication", "publication_page", "public_representation", "publication_history")


def _rls(table: str) -> tuple[str, ...]:
    # Text of `kimoko.core.migrations.enable_tenant_rls`, frozen here (DATABASE_DESIGN.md §4.2).
    return (
        f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON app.{table}"
        " USING (organization_id = app.current_org())"
        " WITH CHECK (organization_id = app.current_org())",
    )


def _raise(code: str) -> str:
    return f"RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '{code}';"


UPGRADE = (
    "CREATE TYPE app.publication_state AS ENUM ('published', 'suspended', 'withdrawn', 'expired')",
    """
    CREATE TABLE app.publication (
      id               uuid CONSTRAINT pk_publication PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_publication_organization_id
                         REFERENCES app.organization (id),
      request_id       uuid NOT NULL,
      document_id      uuid NOT NULL,
      public_slug      text NOT NULL,
      state            app.publication_state NOT NULL DEFAULT 'published',
      published_at     timestamptz NOT NULL,
      expires_at       timestamptz,
      download_terms   text NOT NULL,
      ended_at         timestamptz,
      CONSTRAINT fk_publication_request FOREIGN KEY (request_id, organization_id)
        REFERENCES app.publication_request (id, organization_id),
      CONSTRAINT fk_publication_document FOREIGN KEY (document_id, organization_id)
        REFERENCES app.document (id, organization_id),
      CONSTRAINT uq_publication_request UNIQUE (request_id),
      CONSTRAINT uq_publication_id_org UNIQUE (id, organization_id),
      CONSTRAINT ck_publication_download_terms
        CHECK (download_terms IN ('view_only', 'download_allowed')),
      CONSTRAINT ck_publication_ended
        CHECK ((state IN ('withdrawn', 'expired')) = (ended_at IS NOT NULL))
    )
    """,
    # DB-18: a slug is unique among publications in force only (republish after withdrawal).
    "CREATE UNIQUE INDEX uq_publication_active_slug ON app.publication"
    " (organization_id, public_slug) WHERE state IN ('published', 'suspended')",
    "CREATE INDEX ix_publication_expiry ON app.publication (expires_at) WHERE state = 'published'",
    "CREATE INDEX ix_publication_document ON app.publication (document_id, organization_id)",
    """
    CREATE TABLE app.publication_page (
      id                  uuid CONSTRAINT pk_publication_page PRIMARY KEY,
      organization_id     uuid NOT NULL CONSTRAINT fk_publication_page_organization_id
                            REFERENCES app.organization (id),
      publication_id      uuid NOT NULL,
      source_page_id      uuid NOT NULL,
      public_number       integer NOT NULL,
      included_block_ids  uuid[] NOT NULL,
      is_full_page        boolean NOT NULL,
      public_sha256       char(64) NOT NULL,
      published_at        timestamptz NOT NULL,
      withdrawn_at        timestamptz,
      CONSTRAINT fk_publication_page_publication FOREIGN KEY (publication_id, organization_id)
        REFERENCES app.publication (id, organization_id),
      CONSTRAINT fk_publication_page_source_page FOREIGN KEY (source_page_id, organization_id)
        REFERENCES app.page (id, organization_id),
      CONSTRAINT uq_publication_page UNIQUE (publication_id, source_page_id),
      CONSTRAINT uq_publication_page_id_org UNIQUE (id, organization_id),
      CONSTRAINT ck_publication_page_full
        CHECK (is_full_page = (cardinality(included_block_ids) = 0)),
      CONSTRAINT ck_publication_page_sha256 CHECK (public_sha256 ~ '^[0-9a-f]{64}$')
    )
    """,
    "CREATE INDEX ix_publication_page_source_page"
    " ON app.publication_page (source_page_id, organization_id)",
    f"""
    CREATE FUNCTION app.check_publication_page_number() RETURNS trigger
      LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog AS $$
    BEGIN
      -- A row of another organisation is the policy's to refuse (`WITH CHECK`), not ours.
      IF NEW.organization_id IS DISTINCT FROM app.current_org() THEN
        RETURN NEW;
      END IF;
      -- R6: the public number is the archived page's number, never another one.
      IF NOT EXISTS (
           SELECT 1 FROM app.page p
             JOIN app.publication pub
               ON pub.id = NEW.publication_id AND pub.organization_id = NEW.organization_id
            WHERE p.id = NEW.source_page_id AND p.organization_id = NEW.organization_id
              AND p.document_id = pub.document_id
              AND p.state = 'archived'
              AND p.number = NEW.public_number) THEN
        {_raise("public_number_mismatch")}
      END IF;
      RETURN NEW;
    END
    $$
    """,
    "CREATE TRIGGER trg_publication_page_number BEFORE INSERT ON app.publication_page"
    " FOR EACH ROW EXECUTE FUNCTION app.check_publication_page_number()",
    """
    CREATE TABLE app.public_representation (
      id                       uuid CONSTRAINT pk_public_representation PRIMARY KEY,
      organization_id          uuid NOT NULL CONSTRAINT fk_public_representation_organization_id
                                 REFERENCES app.organization (id),
      publication_page_id      uuid NOT NULL,
      kind                     text NOT NULL,
      public_object_key        text NOT NULL,
      sha256                   char(64) NOT NULL,
      page_count               integer,
      format                   text NOT NULL,
      reused_archival_file     boolean NOT NULL DEFAULT false,
      cleaning_policy_version  integer NOT NULL,
      deleted_at               timestamptz,
      CONSTRAINT fk_public_representation_publication_page
        FOREIGN KEY (publication_page_id, organization_id)
        REFERENCES app.publication_page (id, organization_id),
      CONSTRAINT ck_public_representation_kind CHECK (kind IN ('public_copy', 'light_copy',
        'thumbnail', 'public_text', 'word_positions')),
      CONSTRAINT ck_public_representation_sha256 CHECK (sha256 ~ '^[0-9a-f]{64}$'),
      CONSTRAINT ck_public_representation_cleaning_version CHECK (cleaning_policy_version >= 1)
    )
    """,
    "CREATE INDEX ix_public_representation_publication_page"
    " ON app.public_representation (publication_page_id)",
    """
    CREATE TABLE app.publication_history (
      id               uuid CONSTRAINT pk_publication_history PRIMARY KEY,
      organization_id  uuid NOT NULL CONSTRAINT fk_publication_history_organization_id
                         REFERENCES app.organization (id),
      request_id       uuid,
      publication_id   uuid,
      event            text NOT NULL,
      actor_id         uuid CONSTRAINT fk_publication_history_actor_id
                         REFERENCES app.app_user (id),
      occurred_at      timestamptz NOT NULL DEFAULT now(),
      details          jsonb NOT NULL DEFAULT '{}'::jsonb,
      CONSTRAINT fk_publication_history_request FOREIGN KEY (request_id, organization_id)
        REFERENCES app.publication_request (id, organization_id),
      CONSTRAINT fk_publication_history_publication FOREIGN KEY (publication_id, organization_id)
        REFERENCES app.publication (id, organization_id),
      CONSTRAINT ck_publication_history_event CHECK (event IN ('REQUESTED', 'AUTHORIZED',
        'CHECK_FAILED', 'CHECK_OVERRIDDEN', 'PUBLISHED', 'PAGE_ADDED', 'PAGE_REMOVED', 'SUSPENDED',
        'RESUMED', 'WITHDRAWN', 'EXPIRED', 'REPORTED', 'CANCELLED'))
    )
    """,
    "CREATE INDEX ix_publication_history ON app.publication_history"
    " (organization_id, publication_id, occurred_at)",
    "CREATE INDEX ix_publication_history_request ON app.publication_history (request_id)"
    " WHERE request_id IS NOT NULL",
    "CREATE INDEX ix_publication_history_actor ON app.publication_history (actor_id)"
    " WHERE actor_id IS NOT NULL",
    # R17: append-only for everyone, the owner included (double guarantee with the grants).
    "CREATE TRIGGER trg_a_append_only BEFORE UPDATE OR DELETE ON app.publication_history"
    " FOR EACH ROW EXECUTE FUNCTION app.refuse_append_only()",
    "CREATE TRIGGER trg_a_append_only_truncate BEFORE TRUNCATE ON app.publication_history"
    " FOR EACH STATEMENT EXECUTE FUNCTION app.refuse_append_only()",
    *(statement for table in _TABLES for statement in _rls(table)),
    "GRANT SELECT, INSERT ON app.publication, app.publication_page, app.public_representation,"
    " app.publication_history TO app_rw",
    "GRANT UPDATE (state, ended_at) ON app.publication TO app_rw",
    "GRANT UPDATE (withdrawn_at) ON app.publication_page TO app_rw",
    "GRANT UPDATE (deleted_at) ON app.public_representation TO app_rw",
)

DOWNGRADE = (
    "DROP TABLE app.publication_history",
    "DROP TABLE app.public_representation",
    "DROP TABLE app.publication_page",
    "DROP FUNCTION app.check_publication_page_number()",
    "DROP TABLE app.publication",
    "DROP TYPE app.publication_state",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
