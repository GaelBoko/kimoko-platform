"""What the private search may read, as sub-selects of the statement (INV-4, R21; E9.1).

`search` never names the tables of `documents`: it receives the two sets below and puts them in
its own statement, before ranking, counting and paging. Same rule as `document.read` (the matrix
row of `search.private` is the same, SECURITY_MODEL.md §5), so one rule serves both (H-21).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, select

from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.policies import draft_visibility
from kimoko.modules.documents.repositories.tables import document, page

__all__ = ["readable_document_ids", "visible_draft_page_ids"]


def readable_document_ids(policy: AccessPolicy) -> Select[Any]:
    """The documents the caller reads, in the organisation of the context (RLS adds the rest)."""
    return policy.filter_query(Permission.SEARCH_PRIVATE, select(document.c.id))


def visible_draft_page_ids(policy: AccessPolicy) -> Select[Any]:
    """The drafts the caller sees (R1, DOM-12): author, active guests, own drafts of an
    institutional holding. Never the draft of another author."""
    query = (
        select(page.c.id)
        .join(
            document,
            (document.c.id == page.c.document_id)
            & (document.c.organization_id == page.c.organization_id),
        )
        .where(page.c.state == "draft", draft_visibility(policy.context, page))
    )
    return policy.filter_query(Permission.SEARCH_PRIVATE, query)
