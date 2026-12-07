"""HTTP schemas of `documents` (API_SPECIFICATION.md §8.4). Texts here are data of the author."""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

DocumentStateOut = Literal["in_construction", "archived", "sealed"]
VisibilityOut = Literal["org", "restricted"]


class DocumentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=500)
    slug: str | None = Field(
        default=None, description="Lisible, stable après la 1re page archivée ; déduit du titre."
    )
    description: str | None = Field(default=None, max_length=4000)
    is_institutional: bool = Field(
        default=False, description="Fonds institutionnel : archiviste ou administrateur (DOM-04)."
    )
    internal_visibility: VisibilityOut = "org"
    language: str = "fr"
    category: str | None = Field(default=None, max_length=4000)
    doc_type: str | None = Field(default=None, max_length=4000)
    continues_document_id: UUID | None = Field(
        default=None, description="Document « suite », de la même organisation (DOM-02)."
    )


class DocumentPatch(BaseModel):
    """Champs envoyés seulement ; `null` efface description, catégorie, type et suite."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=500)
    slug: str | None = None
    description: str | None = Field(default=None, max_length=4000)
    category: str | None = Field(default=None, max_length=4000)
    doc_type: str | None = Field(default=None, max_length=4000)
    language: str | None = None
    internal_visibility: VisibilityOut | None = None
    continues_document_id: UUID | None = None


class DocumentOut(BaseModel):
    id: UUID
    slug: str
    title: str
    description: str | None
    author_id: UUID
    is_institutional: bool
    state: DocumentStateOut
    internal_visibility: VisibilityOut
    language: str
    category: str | None
    doc_type: str | None
    continues_document_id: UUID | None
    created_at: datetime
    updated_at: datetime


class PageCountsOut(BaseModel):
    archived: int = Field(description="Pages archivées ou retirées.")
    drafts: int = Field(description="Brouillons visibles de l'appelant (auteur, invités), sinon 0.")


class DocumentDetailOut(DocumentOut):
    pages: PageCountsOut
    can: dict[str, bool]


class DocumentPageOut(BaseModel):
    items: list[DocumentOut]
    next_cursor: str | None


PageStateOut = Literal["draft", "archived", "withdrawn"]
PrecisionOut = Literal["day", "month", "year", "decade", "undated"]


class PageDateModel(BaseModel):
    """`undated` sans dates ; sinon `start` obligatoire, `end` facultative."""

    model_config = ConfigDict(extra="forbid")

    start: Date | None = None
    end: Date | None = None
    precision: PrecisionOut = "undated"


class PageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="", max_length=500)
    section_label: str | None = Field(default=None, max_length=500)
    date: PageDateModel | None = None
    author_label: str | None = Field(default=None, max_length=500)
    unsourced_accepted: bool = False


class PagePatch(BaseModel):
    """Champs envoyés seulement ; `null` efface la section, l'auteur affiché et la date."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=500)
    section_label: str | None = Field(default=None, max_length=500)
    date: PageDateModel | None = None
    author_label: str | None = Field(default=None, max_length=500)
    unsourced_accepted: bool | None = None


class PageOut(BaseModel):
    id: UUID
    document_id: UUID
    state: PageStateOut
    number: int | None
    draft_position: int | None = Field(description="Rang parmi les brouillons visibles.")
    title: str
    section_label: str | None
    date: PageDateModel
    author_label: str | None
    unsourced_accepted: bool
    corrects_page_id: UUID | None
    created_at: datetime
    updated_at: datetime


class PageDetailOut(PageOut):
    can: dict[str, bool]


class PageListOut(BaseModel):
    items: list[PageOut]
    next_cursor: str | None


class DraftOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft_page_ids: list[UUID] = Field(
        max_length=5000, description="Tous les brouillons visibles, dans le nouvel ordre."
    )


class DraftOrderOut(BaseModel):
    items: list[PageOut]
