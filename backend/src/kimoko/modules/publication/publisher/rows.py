"""What the publisher writes to `kimoko_public` (DATABASE_DESIGN.md §16): public data only.

Identifiers are those of the publication objects (`publication.id`, `publication_page.id`,
`organization.id`), never those of private pages or blocks. Blocks have no identifier here: they
are written again with every page (`uq_pub_block_position`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from uuid import UUID

__all__ = [
    "PubBlock",
    "PubNotice",
    "PubOaiRecord",
    "PubOrganization",
    "PubPage",
    "PubPublication",
    "PublicationContent",
]


@dataclass(frozen=True, slots=True, kw_only=True)
class PubOrganization:
    id: UUID
    slug: str
    name: str
    presentation: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True, kw_only=True)
class PubPublication:
    id: UUID
    organization_id: UUID
    slug: str
    title: str
    published_at: datetime
    download_terms: str
    public_page_count: int
    description: str | None = None
    category: str | None = None
    doc_type: str | None = None
    language: str | None = None
    document_date_start: date | None = None
    document_date_end: date | None = None
    date_precision: str | None = None
    expires_at: datetime | None = None
    license: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PubBlock:
    position: int
    type: str
    status: str
    origin: str
    validation_level: str
    is_unsourced: bool  # INV-8
    text_html: str | None = None
    media_key: str | None = None
    caption: str | None = None
    language: str | None = None
    validated_by_name: str | None = None
    validated_at: datetime | None = None
    sources: Sequence[Mapping[str, object]] = ()
    attribution_labels: Sequence[Mapping[str, object]] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class PubPage:
    id: UUID  # = publication_page.id
    number: int
    archived_at: datetime
    citation: str
    public_identifier: str
    is_partial: bool
    public_text: str  # the search entry: text of the published blocks only
    title: str | None = None
    page_date_start: date | None = None
    page_date_end: date | None = None
    date_precision: str | None = None
    public_copy_key: str | None = None
    light_copy_key: str | None = None
    thumbnail_key: str | None = None
    word_positions_key: str | None = None
    public_sha256: str | None = None
    errata_page_number: int | None = None
    corrects_page_number: int | None = None
    blocks: Sequence[PubBlock] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class PubNotice:
    """A withdrawn page (H-02, E12.4b2): its number, date and citation stay, with the public
    notice in place of its content (no title, block, file nor search entry)."""

    id: UUID  # = publication_page.id
    number: int
    archived_at: datetime
    citation: str
    public_identifier: str
    notice: str


@dataclass(frozen=True, slots=True, kw_only=True)
class PubOaiRecord:
    identifier: str  # 'oai:<domain>:<org_slug>/<doc_slug>'
    set_spec: str
    metadata_dc: Mapping[str, object]


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationContent:
    """The whole public state of one publication: after a write, `pub` holds exactly this."""

    organization: PubOrganization
    publication: PubPublication
    pages: Sequence[PubPage]
    oai_record: PubOaiRecord
