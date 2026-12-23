"""E11.1 tables of kimoko_public: the published copy read by the public API.

Revision ID: e11_1_public_tables
Revises: e0_6_public_foundation
Create Date: 2026-12-23

DATABASE_DESIGN.md §16, §23 (E11). Rights come from the default privileges of E0.6:
public_reader reads, publisher_writer writes (INV-3, ARCH-07). No RLS: everything here is
public and rebuildable from the private base. No foreign key towards the private base; the
publisher deletes children before parents (no ON DELETE CASCADE). `pub.incoming_report`
comes with E12. Added checks and index: ADR 0066.
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e11_1_public_tables"
down_revision: str | Sequence[str] | None = "e0_6_public_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE pub.organization (
      id                 uuid PRIMARY KEY,
      slug               text NOT NULL,
      name               text NOT NULL,
      presentation       jsonb NOT NULL DEFAULT '{}'::jsonb,
      CONSTRAINT uq_pub_organization_slug UNIQUE (slug)
    )
    """,
    """
    CREATE TABLE pub.publication (
      id                  uuid PRIMARY KEY,
      organization_id     uuid NOT NULL,
      slug                text NOT NULL,
      title               text NOT NULL,
      description         text,
      category            text,
      doc_type            text,
      language            text,
      document_date_start date,
      document_date_end   date,
      date_precision      text,
      published_at        timestamptz NOT NULL,
      expires_at          timestamptz,
      download_terms      text NOT NULL,
      license             text,
      public_page_count   integer NOT NULL,
      is_active           boolean NOT NULL DEFAULT true,
      updated_at          timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT fk_pub_publication_organization_id
        FOREIGN KEY (organization_id) REFERENCES pub.organization (id),
      CONSTRAINT ck_pub_publication_page_count CHECK (public_page_count >= 0)
    )
    """,
    # DB-18: a slug is unique among active publications only (republish after withdrawal).
    "CREATE UNIQUE INDEX uq_pub_publication_active_slug"
    " ON pub.publication (organization_id, slug) WHERE is_active",
    """
    CREATE TABLE pub.page (
      id                   uuid PRIMARY KEY,
      publication_id       uuid NOT NULL,
      number               integer NOT NULL,
      title                text,
      page_date_start      date,
      page_date_end        date,
      date_precision       text,
      archived_at          timestamptz NOT NULL,
      citation             text NOT NULL,
      public_identifier    text NOT NULL,
      is_partial           boolean NOT NULL,
      is_withdrawn_notice  boolean NOT NULL DEFAULT false,
      withdrawn_notice     text,
      public_copy_key      text,
      light_copy_key       text,
      thumbnail_key        text,
      word_positions_key   text,
      public_sha256        char(64),
      errata_page_number   integer,
      corrects_page_number integer,
      CONSTRAINT fk_pub_page_publication_id
        FOREIGN KEY (publication_id) REFERENCES pub.publication (id),
      CONSTRAINT uq_pub_page_number UNIQUE (publication_id, number),
      CONSTRAINT ck_pub_page_number CHECK (number > 0),
      CONSTRAINT ck_pub_page_sha256 CHECK (public_sha256 ~ '^[0-9a-f]{64}$'),
      CONSTRAINT ck_pub_page_notice CHECK (NOT is_withdrawn_notice OR (
        withdrawn_notice IS NOT NULL AND public_copy_key IS NULL AND light_copy_key IS NULL))
    )
    """,
    """
    CREATE TABLE pub.block (
      id                 uuid PRIMARY KEY,
      page_id            uuid NOT NULL,
      position           integer NOT NULL,
      type               text NOT NULL,
      text_html          text,
      media_key          text,
      caption            text,
      language           text,
      status             text NOT NULL,
      origin             text NOT NULL,
      validation_level   text NOT NULL,
      validated_by_name  text,
      validated_at       timestamptz,
      is_unsourced       boolean NOT NULL,
      sources            jsonb NOT NULL DEFAULT '[]'::jsonb,
      attribution_labels jsonb NOT NULL DEFAULT '[]'::jsonb,
      CONSTRAINT fk_pub_block_page_id FOREIGN KEY (page_id) REFERENCES pub.page (id),
      CONSTRAINT uq_pub_block_position UNIQUE (page_id, position)
    )
    """,
    """
    CREATE TABLE pub.search_entry (
      page_id         uuid PRIMARY KEY,
      publication_id  uuid NOT NULL,
      organization_id uuid NOT NULL,
      category        text,
      doc_type        text,
      page_date_start date,
      title_cache     text,
      public_text     text NOT NULL,
      search_vector   tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('pub.french_unaccent', coalesce(title_cache, '')), 'A') ||
        setweight(to_tsvector('pub.french_unaccent', public_text), 'B')) STORED,
      CONSTRAINT fk_pub_search_entry_page_id FOREIGN KEY (page_id) REFERENCES pub.page (id),
      CONSTRAINT fk_pub_search_entry_publication_id
        FOREIGN KEY (publication_id) REFERENCES pub.publication (id),
      CONSTRAINT fk_pub_search_entry_organization_id
        FOREIGN KEY (organization_id) REFERENCES pub.organization (id)
    )
    """,
    "CREATE INDEX ix_pub_search_fts ON pub.search_entry USING gin (search_vector)",
    "CREATE INDEX ix_pub_search_trgm ON pub.search_entry USING gin (public_text gin_trgm_ops)",
    "CREATE INDEX ix_pub_search_filters"
    " ON pub.search_entry (organization_id, category, doc_type, page_date_start)",
    # ADR 0066: withdrawal and expiry (H-23) delete the entries of one publication.
    "CREATE INDEX ix_pub_search_entry_publication_id ON pub.search_entry (publication_id)",
    """
    CREATE TABLE pub.oai_record (
      identifier     text PRIMARY KEY,
      publication_id uuid NOT NULL,
      set_spec       text NOT NULL,
      datestamp      timestamptz NOT NULL,
      is_deleted     boolean NOT NULL DEFAULT false,
      metadata_dc    jsonb,
      CONSTRAINT ck_pub_oai_record_deleted CHECK (is_deleted = (metadata_dc IS NULL))
    )
    """,
    # DB-26: no foreign key, a deleted record outlives its publication.
    "CREATE INDEX ix_pub_oai_datestamp ON pub.oai_record (set_spec, datestamp)",
)

DOWNGRADE = (
    "DROP TABLE pub.oai_record",
    "DROP TABLE pub.search_entry",
    "DROP TABLE pub.block",
    "DROP TABLE pub.page",
    "DROP TABLE pub.publication",
    "DROP TABLE pub.organization",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
