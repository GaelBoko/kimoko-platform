"""Lightweight Core tables of `app.document`, `app.document_member`, `app.page` and
`app.block`.

`AccessPolicy.filter_query` needs a `Select` over columns (INV-4): the rule of `policies.py` adds
its condition to the same statement. These objects never leave the module.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Uuid, column, table
from sqlalchemy.dialects.postgresql import ENUM

# The native enums of the schema: a bound parameter must carry the enum type (`app.document_state`).
DOCUMENT_STATE = ENUM(
    "in_construction", "archived", "sealed", name="document_state", schema="app", create_type=False
)
DOCUMENT_ORIGIN = ENUM("direct", "import", name="document_origin", schema="app", create_type=False)
PAGE_STATE = ENUM(
    "draft", "archived", "withdrawn", name="page_state", schema="app", create_type=False
)
DATE_PRECISION = ENUM(
    "day",
    "month",
    "year",
    "decade",
    "undated",
    name="date_precision",
    schema="app",
    create_type=False,
)

document = table(
    "document",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("slug", String),
    column("title", String),
    column("description", String),
    column("author_id", Uuid),
    column("is_institutional", Boolean),
    column("origin", DOCUMENT_ORIGIN),
    column("state", DOCUMENT_STATE),
    column("internal_visibility", String),
    column("language", String),
    column("category", String),
    column("doc_type", String),
    column("continues_document_id", Uuid),
    column("created_at", DateTime(timezone=True)),
    column("updated_at", DateTime(timezone=True)),
    schema="app",
)

block = table(
    "block",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("page_id", Uuid),
    schema="app",
)

document_member = table(
    "document_member",
    column("document_id", Uuid),
    column("organization_id", Uuid),
    column("user_id", Uuid),
    column("revoked_at", DateTime(timezone=True)),
    schema="app",
)

page = table(
    "page",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("document_id", Uuid),
    column("state", PAGE_STATE),
    column("number", Integer),
    column("draft_position", Integer),
    column("title", String),
    column("section_label", String),
    column("page_date_start", Date),
    column("page_date_end", Date),
    column("date_precision", DATE_PRECISION),
    column("author_label", String),
    column("unsourced_accepted", Boolean),
    column("corrects_page_id", Uuid),
    column("created_by", Uuid),
    column("created_at", DateTime(timezone=True)),
    column("updated_at", DateTime(timezone=True)),
    schema="app",
)

# DATABASE_DESIGN.md §15.2 (E8.2): the archived errata of a page, under the RLS of `page`.
page_errata = table(
    "v_page_errata",
    column("page_id", Uuid),
    column("erratum_page_id", Uuid),
    column("erratum_number", Integer),
    schema="app",
)
