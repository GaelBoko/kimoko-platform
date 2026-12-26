"""Response schemas of the public API (API_SPECIFICATION.md §10). Slugs and page numbers only:
no internal identifier is exposed (§10, H-18)."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel

__all__ = [
    "BlockMedia",
    "Citation",
    "DateRange",
    "OrganizationBrief",
    "OrganizationList",
    "OrganizationPage",
    "PageBlock",
    "PageLink",
    "PageList",
    "PageNavigation",
    "PageSummary",
    "PublicPage",
    "PublicationBrief",
    "PublicationDetail",
    "PublicationList",
    "PublicationSummary",
    "SearchHit",
    "SearchResults",
    "Trust",
]


class OrganizationBrief(BaseModel):
    slug: str
    name: str


class OrganizationPage(BaseModel):
    slug: str
    name: str
    presentation: dict[str, object]


class OrganizationList(BaseModel):
    items: list[OrganizationBrief]
    next_cursor: str | None


class DateRange(BaseModel):
    start: date | None
    end: date | None
    precision: str | None


class PublicationSummary(BaseModel):
    org: OrganizationBrief
    slug: str
    title: str
    description: str | None
    category: str | None
    doc_type: str | None
    language: str | None
    date: DateRange
    published_at: datetime
    public_page_count: int


class PublicationList(BaseModel):
    items: list[PublicationSummary]
    next_cursor: str | None


class PublicationDetail(PublicationSummary):
    license: str | None
    download_terms: str
    download_allowed: bool
    expires_at: datetime | None


class PageSummary(BaseModel):
    number: int
    title: str | None
    date: DateRange
    is_partial: bool
    withdrawn: bool
    thumbnail: str | None  # API path of the thumbnail, when there is one


class PageList(BaseModel):
    items: list[PageSummary]
    next_cursor: str | None


class Trust(BaseModel):
    status: str
    origin: str
    validation_level: str
    validated_by: str | None
    validated_at: datetime | None


class BlockMedia(BaseModel):
    light: str  # API path: `302` to the light copy of an image, the cleaned PDF of a PDF block
    thumbnail: None = None  # no thumbnail per block in phase 1 (ADR 0075)


class PageBlock(BaseModel):
    position: int
    type: str
    html: str | None
    media: BlockMedia | None
    caption: str | None
    language: str | None
    trust: Trust
    unsourced: bool  # INV-8: always present
    sources: list[dict[str, object]]
    attribution_labels: list[dict[str, object]]


class PublicationBrief(BaseModel):
    org: OrganizationBrief
    slug: str
    title: str


class Citation(BaseModel):
    text: str
    public_identifier: str


class PageLink(BaseModel):
    number: int
    permalink: str


class PageNavigation(BaseModel):
    previous_number: int | None
    next_number: int | None


class PublicPage(BaseModel):
    """API_SPECIFICATION.md §10.2."""

    publication: PublicationBrief
    number: int
    title: str | None
    date: DateRange
    archived_at: datetime
    citation: Citation
    permalink: str
    is_partial: bool
    blocks: list[PageBlock]
    erratum: PageLink | None
    corrects: PageLink | None
    withdrawn_notice: str | None
    download_allowed: bool
    public_sha256: str | None
    navigation: PageNavigation


class SearchHit(BaseModel):
    """One page found by the public search (API_SPECIFICATION.md §10.1; ADR 0076)."""

    publication: PublicationBrief
    number: int
    title: str | None
    date: DateRange
    snippet: str  # escaped text whose only tag is `<mark>`
    citation: Citation
    permalink: str
    page: str  # API path of the page


class SearchResults(BaseModel):
    items: list[SearchHit]
    next_cursor: str | None
    total_estimate: int  # matching public pages, counted up to 1000 inside the filtered query
