"""E0.6 foundation of kimoko_public: extensions, schema pub, French search, default rights.

Revision ID: e0_6_public_foundation
Revises:
Create Date: 2026-12-01

DATABASE_DESIGN.md §1, §3.3, §17, §23 (E0). Only the publisher (publisher_writer) writes here
and the public API (public_reader) only reads (INV-3, ARCH-07). No table before E11.
Self-contained on purpose: a migration never imports code that may change after it.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e0_6_public_foundation"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Trusted extensions, created by the database owner app_owner in the `public` schema (§1).
EXTENSIONS = ("pgcrypto", "unaccent", "pg_trgm", "btree_gist")

# Rights on every table app_owner will create in pub (§3.3). The exception
# `pub.incoming_report` (write-only for public_reader, ARCH-07) is set by its migration (E12).
DEFAULT_PRIVILEGES = (
    ("SELECT", "public_reader"),
    ("SELECT, INSERT, UPDATE, DELETE", "publisher_writer"),
)

UPGRADE = (
    *(f"CREATE EXTENSION {name} WITH SCHEMA public" for name in EXTENSIONS),
    "CREATE SCHEMA pub AUTHORIZATION app_owner",
    "REVOKE ALL ON SCHEMA pub FROM PUBLIC",
    "GRANT USAGE ON SCHEMA pub TO publisher_writer, public_reader",
    *(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE app_owner IN SCHEMA pub GRANT {rights}"
        f" ON TABLES TO {role}"
        for rights, role in DEFAULT_PRIVILEGES
    ),
    "CREATE TEXT SEARCH CONFIGURATION pub.french_unaccent (COPY = pg_catalog.french)",
    "ALTER TEXT SEARCH CONFIGURATION pub.french_unaccent"
    " ALTER MAPPING FOR hword, hword_part, word WITH public.unaccent, pg_catalog.french_stem",
)

DOWNGRADE = (
    "DROP TEXT SEARCH CONFIGURATION pub.french_unaccent",
    *(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE app_owner IN SCHEMA pub REVOKE {rights}"
        f" ON TABLES FROM {role}"
        for rights, role in reversed(DEFAULT_PRIVILEGES)
    ),
    "DROP SCHEMA pub",  # RESTRICT: fails if a later migration left an object behind
    *(f"DROP EXTENSION {name}" for name in reversed(EXTENSIONS)),
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
