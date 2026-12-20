"""Lightweight Core tables the search reads (DATABASE_DESIGN.md §14, E9.1). Read only.

Rights never come from these objects: they come from the sub-selects `documents` hands over
(`readable_document_ids`, `visible_draft_page_ids`), so the rule of `documents` stays the only
one (H-21, R1). The objects never leave the module.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, Uuid, column, table
from sqlalchemy.dialects.postgresql import ENUM, TSVECTOR

PAGE_STATE = ENUM(
    "draft", "archived", "withdrawn", name="page_state", schema="app", create_type=False
)
BLOCK_TYPE = ENUM(
    "text", "image", "pdf", "audio", name="block_type", schema="app", create_type=False
)

doc = table(
    "document",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("title", String),
    schema="app",
)

pg = table(
    "page",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("document_id", Uuid),
    column("state", PAGE_STATE),
    column("number", Integer),
    column("title", String),
    column("page_date_start", Date),
    column("page_date_end", Date),
    column("archived_at", DateTime(timezone=True)),
    schema="app",
)

blk = table(
    "block",
    column("id", Uuid),
    column("organization_id", Uuid),
    column("page_id", Uuid),
    column("position", Integer),
    column("type", BLOCK_TYPE),
    column("text_plain", Text),
    schema="app",
)

page_text = table(
    "page_text",
    column("organization_id", Uuid),
    column("page_id", Uuid),
    column("block_id", Uuid),
    column("is_current", Boolean),
    column("plain_text", Text),
    column("search_vector", TSVECTOR),
    schema="app",
)
