"""Assembly of the public state of one publication (E11.3b2, ADR 0072). Pure: no I/O.

From what the publisher has read (request options, document, organisation, the archived pages and
their blocks), what the copy domain kept (`PageCopy`, ADR 0068) and the files made
(`PublicFile`, ADR 0069, 0070), it builds:

- the `PublicationContent` written to `pub` (`repositories.public_zone.write_publication`);
- for each page, the private rows `publication_page` and `public_representation` (with `block_id`
  for the media of a block) and the files to put in the bucket `public`, under their keys.

Rules:
- `is_unsourced` comes from `PageCopy` (INV-8); a block not kept has neither row nor file (INV-3):
  a file of another block refuses the page.
- `media_key`: the light copy of an image block, the cleaned PDF of a PDF block. An audio block
  is not publishable (ADR 0067); a missing media or page copy refuses: nothing is half published.
- `publication_page.public_sha256` = hash of the page's public copy (`block_id` NULL).
- Citation: `documents.api.citation_text` in `fr`, under the public title of the request (choice
  validated for E11.3b2); public identifier `{org_slug}/{doc_slug}/p/{number}` (H-18).
- Licence, download terms, expiry: options of the request (`app.document` has neither licence nor
  dates, the publication dates stay NULL).
- Errata (ADR 0072, decision 8): `corrects_page_number` and `errata_page_number` only when the
  other page is in the same publication, otherwise the number would reveal a private page (INV-9).
- OAI (decision 9): a minimal Dublin Core.
- Identifiers (decision 1): `resolve_ids` takes those of the private publication of the request,
  else those of the active `pub` publication of the same slug (pages by number), else new ones.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from kimoko.core import ids
from kimoko.modules.archiving.api import to_html
from kimoko.modules.documents.api import (
    SourceBlock,
    SourceDocument,
    SourcePage,
    SourcePageWithBlocks,
    citation_text,
)
from kimoko.modules.identity.api import OrganizationBrief
from kimoko.modules.publication.domain.copy_files import (
    CLEANING_POLICY_VERSION,
    PublicCopyError,
    PublicFile,
    PublicFileKind,
)
from kimoko.modules.publication.domain.options import RequestOptions
from kimoko.modules.publication.domain.public_copy import PageCopy, public_identifier
from kimoko.modules.publication.publisher.keys import public_object_key
from kimoko.modules.publication.publisher.rows import (
    PubBlock,
    PublicationContent,
    PubNotice,
    PubOaiRecord,
    PubOrganization,
    PubPage,
    PubPublication,
)

__all__ = [
    "AssembledPage",
    "AssembledPublication",
    "PageInput",
    "PrivateIds",
    "PublicIds",
    "PublicationIds",
    "RepresentationRow",
    "assemble",
    "assemble_notice",
    "assemble_page",
    "public_publication",
    "resolve_ids",
]

CITATION_LOCALE: Final = "fr"
_TEXT: Final = "text"
_IMAGE: Final = "image"
_PDF: Final = "pdf"
# The file that `media_key` points to, for each media block type.
_MEDIA_KIND: Final = {_IMAGE: PublicFileKind.LIGHT_COPY, _PDF: PublicFileKind.PUBLIC_COPY}


@dataclass(frozen=True, slots=True)
class PageInput:
    source: SourcePageWithBlocks
    copy: PageCopy  # `select_page_copy`: a page without kept block has no input
    files: tuple[PublicFile, ...]  # the page's files and the media of its kept blocks


@dataclass(frozen=True, slots=True)
class PrivateIds:
    """The private publication of the request: its pages keyed by source page id."""

    publication_id: UUID
    page_ids: Mapping[UUID, UUID]


@dataclass(frozen=True, slots=True)
class PublicIds:
    """The active `pub` publication of the same organisation and slug: its pages by number."""

    publication_id: UUID
    page_ids: Mapping[int, UUID]


@dataclass(frozen=True, slots=True)
class PublicationIds:
    publication_id: UUID
    page_ids: Mapping[UUID, UUID]  # source page id -> `publication_page.id` (= `pub.page.id`)


@dataclass(frozen=True, slots=True)
class RepresentationRow:
    publication_page_id: UUID
    kind: PublicFileKind
    public_object_key: str
    sha256: str
    format: str
    page_count: int | None
    reused_archival_file: bool
    cleaning_policy_version: int
    block_id: UUID | None  # the media of a block; None for the files of the page


@dataclass(frozen=True, slots=True)
class AssembledPage:
    publication_page_id: UUID
    source_page_id: UUID
    number: int
    included_block_ids: tuple[UUID, ...]  # empty = the whole page
    public_sha256: str
    representations: tuple[RepresentationRow, ...]
    uploads: tuple[tuple[str, PublicFile], ...]  # (key in the bucket `public`, file)

    @property
    def is_full_page(self) -> bool:
        return not self.included_block_ids


@dataclass(frozen=True, slots=True)
class AssembledPublication:
    publication_id: UUID
    public_slug: str
    published_at: datetime
    expires_at: datetime | None
    download_terms: str
    content: PublicationContent
    pages: tuple[AssembledPage, ...]  # by number


def resolve_ids(
    pages: Sequence[tuple[UUID, int]],
    *,
    private: PrivateIds | None,
    public: PublicIds | None,
) -> PublicationIds:
    """`pages`: (source page id, number). Decision 1 of ADR 0072: a replay writes the same rows
    and the same keys, never a second active publication."""
    if private is not None:
        publication_id = private.publication_id
    elif public is not None:
        publication_id = public.publication_id
    else:
        publication_id = ids.new_id()
    public_pages: Mapping[int, UUID] = (
        public.page_ids if public is not None and public.publication_id == publication_id else {}
    )
    private_pages: Mapping[UUID, UUID] = private.page_ids if private is not None else {}
    page_ids = {
        source_id: private_pages.get(source_id) or public_pages.get(number) or ids.new_id()
        for source_id, number in pages
    }
    return PublicationIds(publication_id, page_ids)


def assemble(
    *,
    publication_ids: PublicationIds,
    organization: OrganizationBrief,
    document: SourceDocument,
    options: RequestOptions,
    pages: Sequence[PageInput],
    validator_names: Mapping[UUID, str],
    published_at: datetime,
    oai_domain: str,
    portal_url: str,
) -> AssembledPublication:
    ordered = sorted(pages, key=lambda page: page.copy.number)
    numbers = {page.source.page.id: page.copy.number for page in ordered}
    if len(set(numbers.values())) != len(numbers):
        raise PublicCopyError("duplicate_page_number")
    errata = _errata(ordered, numbers)
    publication = public_publication(
        publication_ids.publication_id,
        organization,
        document,
        options,
        published_at=published_at,
        page_count=len(ordered),
    )
    assembled: list[AssembledPage] = []
    pub_pages: list[PubPage] = []
    for page in ordered:
        page_id = publication_ids.page_ids[page.source.page.id]
        row, pub_page = assemble_page(
            page,
            page_id,
            organization,
            document,
            options,
            publication_ids.publication_id,
            validator_names,
            corrects=numbers.get(page.source.page.corrects_page_id)
            if page.source.page.corrects_page_id is not None
            else None,
            erratum=errata.get(page.source.page.id),
        )
        assembled.append(row)
        pub_pages.append(pub_page)
    content = PublicationContent(
        organization=PubOrganization(
            id=organization.id,
            slug=organization.slug,
            name=organization.name,
            presentation=organization.public_profile,
        ),
        publication=publication,
        pages=tuple(pub_pages),
        oai_record=_oai(organization, document, options, published_at, oai_domain, portal_url),
    )
    return AssembledPublication(
        publication_id=publication_ids.publication_id,
        public_slug=document.slug,
        published_at=published_at,
        expires_at=options.expires_at,
        download_terms=options.download_terms,
        content=content,
        pages=tuple(assembled),
    )


def _errata(pages: Sequence[PageInput], numbers: Mapping[UUID, int]) -> dict[UUID, int]:
    """Corrected page -> number of its erratum, both in this publication; with several errata,
    the latest (highest number)."""
    errata: dict[UUID, int] = {}
    for page in pages:
        corrected = page.source.page.corrects_page_id
        if corrected is not None and corrected in numbers:
            errata[corrected] = max(errata.get(corrected, 0), page.copy.number)
    return errata


def public_publication(
    publication_id: UUID,
    organization: OrganizationBrief,
    document: SourceDocument,
    options: RequestOptions,
    *,
    published_at: datetime,
    page_count: int,
) -> PubPublication:
    """The `pub.publication` row; a future page is written under it too (E11.7b, ADR 0080)."""
    return PubPublication(
        id=publication_id,
        organization_id=organization.id,
        slug=document.slug,
        title=options.public_title,
        description=options.public_description,
        category=document.category,
        doc_type=document.doc_type,
        language=document.language,
        published_at=published_at,
        expires_at=options.expires_at,
        download_terms=options.download_terms,
        license=options.license,
        public_page_count=page_count,
    )


def assemble_notice(
    page: SourcePage,
    page_id: UUID,
    organization: OrganizationBrief,
    document: SourceDocument,
    options: RequestOptions,
    notice: str,
) -> PubNotice:
    """The notice of a withdrawn page (H-02, E12.4b2): the citation and the public identifier of
    the page, as `assemble_page` makes them, and the public notice in place of its content."""
    if page.number is None or page.archived_at is None:
        raise PublicCopyError("page_not_archived")  # INV-3: a draft was never published
    return PubNotice(
        id=page_id,
        number=page.number,
        archived_at=page.archived_at,
        citation=citation_text(
            page.archived_at, title=options.public_title, number=page.number, locale=CITATION_LOCALE
        ),
        public_identifier=public_identifier(organization.slug, document.slug, page.number),
        notice=notice,
    )


def assemble_page(
    page: PageInput,
    page_id: UUID,
    organization: OrganizationBrief,
    document: SourceDocument,
    options: RequestOptions,
    publication_id: UUID,
    names: Mapping[UUID, str],
    *,
    corrects: int | None,
    erratum: int | None,
) -> tuple[AssembledPage, PubPage]:
    """One page: its private rows, files and `pub` row. `corrects` and `erratum` are the numbers
    of the other page only when it is published in the same publication (INV-9). Used alone for a
    future page (E11.7b, ADR 0080)."""
    source, copy = page.source.page, page.copy
    if source.number != copy.number or source.id != copy.page_id:
        raise PublicCopyError("page_mismatch")
    if source.archived_at is None:
        raise PublicCopyError("page_not_archived")  # INV-3
    kept = {block.id for block in copy.blocks}
    if any(file.block_id is not None and file.block_id not in kept for file in page.files):
        raise PublicCopyError("file_of_unpublished_block")  # INV-3

    keyed = [
        (public_object_key(organization.id, publication_id, page_id, file), file)
        for file in page.files
    ]
    page_keys = {file.kind: key for key, file in keyed if file.block_id is None}
    page_files = {file.kind: file for file in page.files if file.block_id is None}
    copy_file = page_files.get(PublicFileKind.PUBLIC_COPY)
    if copy_file is None:
        raise PublicCopyError("missing_page_copy")

    sources = {block.id: block for block in page.source.blocks}
    blocks = tuple(
        _block(sources[public.id], public.is_unsourced, keyed, names) for public in copy.blocks
    )
    pub_page = PubPage(
        id=page_id,
        number=copy.number,
        title=source.title,
        page_date_start=source.page_date_start,
        page_date_end=source.page_date_end,
        date_precision=source.date_precision,
        archived_at=source.archived_at,
        citation=citation_text(
            source.archived_at,
            title=options.public_title,
            number=copy.number,
            locale=CITATION_LOCALE,
        ),
        public_identifier=public_identifier(organization.slug, document.slug, copy.number),
        is_partial=copy.is_partial,
        public_text=copy.public_text,
        public_copy_key=page_keys[PublicFileKind.PUBLIC_COPY],
        light_copy_key=page_keys.get(PublicFileKind.LIGHT_COPY),  # none in phase 1 (ADR 0069)
        thumbnail_key=page_keys.get(PublicFileKind.THUMBNAIL),
        word_positions_key=page_keys.get(PublicFileKind.WORD_POSITIONS),
        public_sha256=copy_file.sha256,
        errata_page_number=erratum,
        corrects_page_number=corrects,
        blocks=blocks,
    )
    representations = tuple(
        RepresentationRow(
            publication_page_id=page_id,
            kind=file.kind,
            public_object_key=key,
            sha256=file.sha256,
            format=file.media_type,
            page_count=file.page_count,
            reused_archival_file=file.reused_archival_file,
            cleaning_policy_version=CLEANING_POLICY_VERSION,
            block_id=file.block_id,
        )
        for key, file in keyed
    )
    row = AssembledPage(
        publication_page_id=page_id,
        source_page_id=source.id,
        number=copy.number,
        included_block_ids=tuple(block.id for block in copy.blocks) if copy.is_partial else (),
        public_sha256=copy_file.sha256,
        representations=representations,
        uploads=tuple(keyed),
    )
    return row, pub_page


def _block(
    block: SourceBlock,
    is_unsourced: bool,
    keyed: Sequence[tuple[str, PublicFile]],
    names: Mapping[UUID, str],
) -> PubBlock:
    text_html: str | None = None
    media_key: str | None = None
    if block.type == _TEXT:
        text_html = to_html(block.text_content) if block.text_content is not None else None
    elif block.type in _MEDIA_KIND:
        kind = _MEDIA_KIND[block.type]
        media_key = next(
            (key for key, file in keyed if file.block_id == block.id and file.kind is kind), None
        )
        if media_key is None:
            raise PublicCopyError("missing_block_media")
    else:  # audio (ADR 0067) or a type the publisher does not know
        raise PublicCopyError("block_type_not_publishable")
    return PubBlock(
        position=block.position,
        type=block.type,
        status=block.status,
        origin=block.origin,
        validation_level=block.validation_level,
        is_unsourced=is_unsourced,  # INV-8
        text_html=text_html,
        media_key=media_key,
        caption=block.caption,
        language=block.language,
        validated_by_name=names.get(block.validated_by) if block.validated_by else None,
        validated_at=block.validated_at,
    )


def _oai(
    organization: OrganizationBrief,
    document: SourceDocument,
    options: RequestOptions,
    published_at: datetime,
    domain: str,
    portal_url: str,
) -> PubOaiRecord:
    """Dublin Core of the publication (ADR 0072, decision 9; ADR 0077). No `creator`: no personal
    data goes out (the organisation is the publisher). The portal URL is the second identifier."""
    local = f"{organization.slug}/{document.slug}"
    metadata: dict[str, object] = {
        "title": [options.public_title],
        "publisher": [organization.name],
        "identifier": [local, f"{portal_url.rstrip('/')}/p/{local}"],
        "date": [published_at.date().isoformat()],
        "language": [document.language],
        "format": ["text/html"],
    }
    if options.public_description:
        metadata["description"] = [options.public_description]
    if document.doc_type:
        metadata["type"] = [document.doc_type]
    if document.category:
        metadata["subject"] = [document.category]
    if options.license is not None:
        metadata["rights"] = [options.license]
    return PubOaiRecord(
        identifier=f"oai:{domain}:{local}", set_spec=organization.slug, metadata_dc=metadata
    )
