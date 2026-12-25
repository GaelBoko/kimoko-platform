"""Response schemas of the public API (API_SPECIFICATION.md §10). Slugs and page numbers only:
no internal identifier is exposed (§10, H-18)."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel

__all__ = [
    "DateRange",
    "OrganizationBrief",
    "OrganizationList",
    "OrganizationPage",
    "PublicationDetail",
    "PublicationList",
    "PublicationSummary",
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
