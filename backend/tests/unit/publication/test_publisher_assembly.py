"""Assembly of the public state of a publication (E11.3b2; ADR 0072; INV-3, INV-8, INV-9, H-18).

Pure: the request options, the document, the organisation, the archived pages read and the files
made give the `PublicationContent` of `pub`, the private rows and the uploads. A private field not
published (author label, section label, a block left out, the private document title, private
ids) never reaches the content nor a key (canary).
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from uuid import UUID

import pytest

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
from kimoko.modules.publication.domain.public_copy import PageCopy, PublicBlock
from kimoko.modules.publication.publisher.assembly import (
    AssembledPublication,
    PageInput,
    PrivateIds,
    PublicationIds,
    PublicIds,
    assemble,
    assemble_notice,
    resolve_ids,
)
from kimoko.modules.publication.publisher.keys import public_object_key

CANARY = "canarieE113b2"
ORG = UUID("0193a1b2-0000-7000-8000-0000000005a1")
VALIDATOR = UUID("0193a1b2-0000-7000-8000-0000000005a2")
PUBLICATION = UUID("0193a1b2-0000-7000-8000-0000000005b1")
DOCUMENT = UUID("0193a1b2-0000-7000-8000-0000000005d1")
AT = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
ARCHIVED = datetime(2026, 11, 23, 15, 30, tzinfo=UTC)
EXPIRES = datetime(2027, 12, 31, tzinfo=UTC)
DOMAIN = "kimoko.test"
PORTAL = "https://portail.kimoko.test/"

ORGANIZATION = OrganizationBrief(
    id=ORG, slug="fonds-test", name="Fonds de test", public_profile={"about": "Présentation"}
)
DOC = SourceDocument(
    id=DOCUMENT,
    slug="mouyondzi",
    title=f"Titre privé {CANARY}",
    description=f"Description privée {CANARY}",
    language="fr",
    category="memoire",
    doc_type="carnet",
)
OPTIONS = RequestOptions(
    public_title="Mouyondzi, mémoire du village",
    public_description="Carnet publié",
    license="CC-BY-4.0",
    download_terms="download_allowed",
    expires_at=EXPIRES,
)
PROSEMIRROR = {
    "type": "doc",
    "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Bonjour"}]}],
}
PDF = b"%PDF-1.7 fictive"
WEBP = b"RIFF0000WEBPVP8 "


def uid(n: int) -> UUID:
    return UUID(f"0193a1b2-0000-7000-8000-{n:012x}")


def source_page(
    page_id: UUID,
    number: int,
    *,
    corrects: UUID | None = None,
    archived: datetime | None = ARCHIVED,
) -> SourcePage:
    return SourcePage(
        id=page_id,
        number=number,
        state="archived",
        title=f"Page {number}",
        page_date_start=date(1960, 8, 15),
        page_date_end=None,
        date_precision="day",
        author_label=f"Auteur {CANARY}",
        section_label=f"Section {CANARY}",
        archived_at=archived,
        corrects_page_id=corrects,
        archival_file_id=uid(0xF000 + number),
    )


def source_block(
    block_id: UUID,
    page_id: UUID,
    position: int,
    block_type: str = "text",
    *,
    validated_by: UUID | None = None,
    caption: str | None = None,
    text_content: dict[str, object] | None = None,
) -> SourceBlock:
    return SourceBlock(
        id=block_id,
        page_id=page_id,
        position=position,
        type=block_type,
        language="fr",
        caption=caption,
        sensitivity="none",
        source_count=0,
        status="documented_fact",
        origin="human",
        validation_level="validated" if validated_by else "proposed",
        validated_by=validated_by,
        validated_at=AT if validated_by else None,
        text_content=(text_content or PROSEMIRROR) if block_type == "text" else None,
        file_id=None if block_type == "text" else uid(0xE000 + position),
    )


def page_files(*, positions: bool = True) -> list[PublicFile]:
    files = [
        PublicFile.of(PublicFileKind.PUBLIC_COPY, PDF, "application/pdf", page_count=1),
        PublicFile.of(PublicFileKind.THUMBNAIL, WEBP, "image/webp"),
        PublicFile.of(PublicFileKind.PUBLIC_TEXT, b"Bonjour", "text/plain; charset=utf-8"),
    ]
    if positions:
        files.append(PublicFile.of(PublicFileKind.WORD_POSITIONS, b"{}", "application/json"))
    return files


def page_input(
    number: int,
    blocks: Sequence[SourceBlock],
    *,
    kept: Sequence[UUID] | None = None,
    unsourced: Sequence[UUID] = (),
    files: Sequence[PublicFile] | None = None,
    corrects: UUID | None = None,
    page_id: UUID | None = None,
) -> PageInput:
    page_id = page_id or blocks[0].page_id
    kept_ids = list(kept) if kept is not None else [b.id for b in blocks]
    by_id = {b.id: b for b in blocks}
    copy = PageCopy(
        page_id=page_id,
        number=number,
        is_partial=len(kept_ids) < len(blocks),
        blocks=tuple(
            PublicBlock(b, by_id[b].position, by_id[b].type, b in unsourced) for b in kept_ids
        ),
        public_text="Bonjour",
        word_positions={"version": 1, "blocks": []},
    )
    return PageInput(
        source=SourcePageWithBlocks(source_page(page_id, number, corrects=corrects), tuple(blocks)),
        copy=copy,
        files=tuple(files if files is not None else page_files()),
    )


def ids_for(*pages: PageInput) -> PublicationIds:
    return PublicationIds(
        PUBLICATION, {p.source.page.id: uid(0xA000 + p.copy.number) for p in pages}
    )


def run(
    *pages: PageInput,
    options: RequestOptions = OPTIONS,
    names: dict[UUID, str] | None = None,
) -> AssembledPublication:
    return assemble(
        publication_ids=ids_for(*pages),
        organization=ORGANIZATION,
        document=DOC,
        options=options,
        pages=pages,
        validator_names=names or {},
        published_at=AT,
        oai_domain=DOMAIN,
        portal_url=PORTAL,
    )


def text_page(number: int, n_blocks: int = 1, **kwargs: object) -> PageInput:
    page_id = uid(0x100 * number)
    blocks = [source_block(uid(0x100 * number + i), page_id, i) for i in range(1, n_blocks + 1)]
    return page_input(number, blocks, **kwargs)  # type: ignore[arg-type]


def key(page_id: UUID, file: PublicFile) -> str:
    return public_object_key(ORG, PUBLICATION, page_id, file)


# --- whole and partial pages -----------------------------------------------------------------


def test_a_whole_page_gives_its_keys_hash_and_representations():
    page = text_page(1)
    result = run(page)
    (row,) = result.pages
    page_id = uid(0xA001)
    copy_file = page.files[0]
    assert row.publication_page_id == page_id
    assert row.source_page_id == page.source.page.id
    assert row.included_block_ids == ()
    assert row.is_full_page
    assert row.public_sha256 == hashlib.sha256(PDF).hexdigest() == copy_file.sha256
    (pub_page,) = result.content.pages
    assert pub_page.id == page_id
    assert pub_page.is_partial is False
    assert pub_page.public_copy_key == key(page_id, copy_file)
    assert pub_page.thumbnail_key == key(page_id, page.files[1])
    assert pub_page.word_positions_key == key(page_id, page.files[3])
    assert pub_page.light_copy_key is None
    assert pub_page.public_sha256 == copy_file.sha256
    assert pub_page.public_text == "Bonjour"
    assert len(row.representations) == len(page.files)
    for representation, file in zip(row.representations, page.files, strict=True):
        assert representation.publication_page_id == page_id
        assert representation.kind is file.kind
        assert representation.public_object_key == key(page_id, file)
        assert representation.sha256 == file.sha256
        assert representation.format == file.media_type
        assert representation.page_count == file.page_count
        assert representation.reused_archival_file == file.reused_archival_file
        assert representation.cleaning_policy_version == CLEANING_POLICY_VERSION
        assert representation.block_id is None
    assert row.uploads == tuple((key(page_id, f), f) for f in page.files)


def test_a_page_without_positions_has_no_positions_key():
    result = run(text_page(1, files=page_files(positions=False)))
    assert result.content.pages[0].word_positions_key is None


def test_a_partial_page_lists_its_kept_blocks():
    page_id = uid(0x100)
    blocks = [source_block(uid(0x101 + i), page_id, i + 1) for i in range(3)]
    kept = [blocks[0].id, blocks[2].id]
    result = run(page_input(1, blocks, kept=kept))
    (row,) = result.pages
    assert row.included_block_ids == tuple(kept)
    assert not row.is_full_page
    assert result.content.pages[0].is_partial is True
    assert [b.position for b in result.content.pages[0].blocks] == [1, 3]


# --- blocks -----------------------------------------------------------------------------------


@pytest.mark.parametrize("unsourced", [True, False])
def test_is_unsourced_is_taken_from_the_page_copy(unsourced: bool):  # INV-8
    page = text_page(1)
    block_id = page.source.blocks[0].id
    page = page_input(1, page.source.blocks, unsourced=[block_id] if unsourced else [])
    assert run(page).content.pages[0].blocks[0].is_unsourced is unsourced


def test_a_text_block_has_its_safe_html_and_metadata():
    page_id = uid(0x100)
    block = source_block(uid(0x101), page_id, 1, validated_by=VALIDATOR, caption="Légende")
    result = run(page_input(1, [block]), names={VALIDATOR: "Aimée Validatrice"})
    (pub,) = result.content.pages[0].blocks
    assert pub.text_html == to_html(PROSEMIRROR)
    assert pub.media_key is None
    assert pub.type == "text"
    assert pub.caption == "Légende"
    assert pub.language == "fr"
    assert (pub.status, pub.origin, pub.validation_level) == (
        "documented_fact",
        "human",
        "validated",
    )
    assert pub.validated_by_name == "Aimée Validatrice"
    assert pub.validated_at == AT


def test_an_unknown_validator_has_no_name():
    page_id = uid(0x100)
    block = source_block(uid(0x101), page_id, 1, validated_by=VALIDATOR)
    assert run(page_input(1, [block])).content.pages[0].blocks[0].validated_by_name is None


def test_an_image_block_points_to_its_light_copy_and_a_pdf_block_to_its_copy():
    page_id = uid(0x100)
    image = source_block(uid(0x101), page_id, 1, "image")
    pdf = source_block(uid(0x102), page_id, 2, "pdf")
    image_light = PublicFile.of(
        PublicFileKind.LIGHT_COPY, WEBP + b"L", "image/webp", block_id=image.id
    )
    image_thumb = PublicFile.of(
        PublicFileKind.THUMBNAIL, WEBP + b"T", "image/webp", block_id=image.id
    )
    pdf_copy = PublicFile.of(
        PublicFileKind.PUBLIC_COPY, PDF + b"B", "application/pdf", block_id=pdf.id, page_count=2
    )
    files = [*page_files(), image_light, image_thumb, pdf_copy]
    result = run(page_input(1, [image, pdf], files=files))
    publication_page = uid(0xA001)
    blocks = result.content.pages[0].blocks
    assert blocks[0].media_key == key(publication_page, image_light)
    assert blocks[0].text_html is None
    assert blocks[1].media_key == key(publication_page, pdf_copy)
    # The page's own copy is the page-level file, not the PDF of the block.
    assert result.content.pages[0].public_copy_key == key(publication_page, files[0])
    by_block = {
        (r.kind, r.block_id) for r in result.pages[0].representations if r.block_id is not None
    }
    assert by_block == {
        (PublicFileKind.LIGHT_COPY, image.id),
        (PublicFileKind.THUMBNAIL, image.id),
        (PublicFileKind.PUBLIC_COPY, pdf.id),
    }


# --- refusals ---------------------------------------------------------------------------------


def refused(*pages: PageInput) -> str:
    with pytest.raises(PublicCopyError) as error:
        run(*pages)
    return error.value.code


def test_an_audio_block_is_not_publishable():  # ADR 0067
    page_id = uid(0x100)
    audio = source_block(uid(0x101), page_id, 1, "audio")
    assert refused(page_input(1, [audio])) == "block_type_not_publishable"


def test_a_missing_block_media_refuses():
    page_id = uid(0x100)
    image = source_block(uid(0x101), page_id, 1, "image")
    thumb_only = PublicFile.of(PublicFileKind.THUMBNAIL, WEBP, "image/webp", block_id=image.id)
    assert refused(page_input(1, [image], files=[*page_files(), thumb_only])) == (
        "missing_block_media"
    )


def test_a_missing_page_copy_refuses():
    files = [f for f in page_files() if f.kind is not PublicFileKind.PUBLIC_COPY]
    assert refused(text_page(1, files=files)) == "missing_page_copy"


def test_a_block_copy_is_not_the_page_copy():
    page_id = uid(0x100)
    pdf = source_block(uid(0x101), page_id, 1, "pdf")
    only_block = PublicFile.of(PublicFileKind.PUBLIC_COPY, PDF, "application/pdf", block_id=pdf.id)
    assert refused(page_input(1, [pdf], files=[only_block])) == "missing_page_copy"


def test_a_file_of_a_block_left_out_refuses():  # INV-3
    page_id = uid(0x100)
    kept = source_block(uid(0x101), page_id, 1)
    left = source_block(uid(0x102), page_id, 2, "image")
    stray = PublicFile.of(PublicFileKind.LIGHT_COPY, WEBP, "image/webp", block_id=left.id)
    page = page_input(1, [kept, left], kept=[kept.id], files=[*page_files(), stray])
    assert refused(page) == "file_of_unpublished_block"


def test_a_number_out_of_step_with_the_source_refuses():
    page = text_page(1)
    assert refused(replace(page, copy=replace(page.copy, number=2))) == "page_mismatch"


def test_a_copy_of_another_page_refuses():
    page = text_page(1)
    assert refused(replace(page, copy=replace(page.copy, page_id=uid(0xBAD)))) == "page_mismatch"


def test_a_page_without_archiving_date_refuses():  # INV-3
    page = text_page(1)
    source = replace(page.source, page=replace(page.source.page, archived_at=None))
    assert refused(replace(page, source=source)) == "page_not_archived"


def test_two_pages_under_one_number_refuse():
    first = text_page(1)
    other_id = uid(0x900)
    second = page_input(1, [source_block(uid(0x901), other_id, 1)])
    assert refused(first, second) == "duplicate_page_number"


# --- errata (INV-9) ---------------------------------------------------------------------------


def test_errata_link_two_pages_of_the_same_publication():
    corrected = text_page(1)
    erratum = text_page(3, corrects=corrected.source.page.id)
    later = text_page(5, corrects=corrected.source.page.id)
    pages = {p.number: p for p in run(later, corrected, erratum).content.pages}
    assert pages[1].errata_page_number == 5  # the latest erratum
    assert pages[1].corrects_page_number is None
    assert pages[3].corrects_page_number == 1
    assert pages[5].corrects_page_number == 1
    assert pages[3].errata_page_number is None


def test_an_erratum_of_a_page_outside_the_publication_names_no_number():
    erratum = text_page(4, corrects=uid(0x7777))  # the corrected page is not published
    (page,) = run(erratum).content.pages
    assert page.corrects_page_number is None
    assert page.errata_page_number is None


def test_a_corrected_page_whose_erratum_is_not_published_names_no_number():
    corrected = text_page(2)
    (page,) = run(corrected).content.pages
    assert page.errata_page_number is None


# --- the notice of a withdrawn page (H-02, E12.4b2) --------------------------------------------


def test_a_notice_keeps_the_citation_and_identifier_of_the_page_and_nothing_else():
    page = replace(source_page(uid(1), 12), state="withdrawn")
    notice = assemble_notice(page, uid(2), ORGANIZATION, DOC, OPTIONS, "Page retirée.")
    assert notice.id == uid(2)
    assert notice.number == 12
    assert notice.archived_at == ARCHIVED
    assert notice.citation == "Mouyondzi, mémoire du village, page 12, archivée le 23/11/2026"
    assert notice.public_identifier == "fonds-test/mouyondzi/p/12"
    assert notice.notice == "Page retirée."
    assert CANARY not in repr(notice)  # neither the private title nor the page labels
    assert "Page 12" not in repr(notice)


def test_a_draft_has_no_notice():  # INV-3: never published
    with pytest.raises(PublicCopyError, match="page_not_archived"):
        assemble_notice(
            source_page(uid(1), 3, archived=None), uid(2), ORGANIZATION, DOC, OPTIONS, "x"
        )


# --- citation, identifier, publication --------------------------------------------------------


def test_citation_and_public_identifier():
    (page,) = run(text_page(12)).content.pages
    assert page.citation == citation_text(
        ARCHIVED, title=OPTIONS.public_title, number=12, locale="fr"
    )
    assert page.citation == "Mouyondzi, mémoire du village, page 12, archivée le 23/11/2026"
    assert page.public_identifier == "fonds-test/mouyondzi/p/12"
    assert page.archived_at == ARCHIVED
    assert page.title == "Page 12"
    assert page.page_date_start == date(1960, 8, 15)
    assert page.date_precision == "day"


def test_the_publication_takes_the_request_options_and_the_document_slug():
    result = run(text_page(3), text_page(1), text_page(2))
    publication = result.content.publication
    assert publication.id == PUBLICATION == result.publication_id
    assert publication.organization_id == ORG
    assert publication.slug == "mouyondzi" == result.public_slug
    assert publication.title == OPTIONS.public_title
    assert publication.description == "Carnet publié"
    assert publication.license == "CC-BY-4.0"
    assert publication.download_terms == "download_allowed" == result.download_terms
    assert publication.expires_at == EXPIRES == result.expires_at
    assert publication.published_at == AT == result.published_at
    assert (publication.category, publication.doc_type, publication.language) == (
        "memoire",
        "carnet",
        "fr",
    )
    assert publication.document_date_start is None
    assert publication.public_page_count == 3
    assert [p.number for p in result.content.pages] == [1, 2, 3]
    assert [p.number for p in result.pages] == [1, 2, 3]
    organization = result.content.organization
    assert (organization.id, organization.slug, organization.name) == (
        ORG,
        "fonds-test",
        "Fonds de test",
    )
    assert organization.presentation == {"about": "Présentation"}


# --- OAI ----------------------------------------------------------------------------------------


def test_oai_dublin_core():
    record = run(text_page(1)).content.oai_record
    assert record.identifier == "oai:kimoko.test:fonds-test/mouyondzi"
    assert record.set_spec == "fonds-test"
    assert record.metadata_dc == {
        "title": [OPTIONS.public_title],
        "description": ["Carnet publié"],
        "publisher": ["Fonds de test"],
        "type": ["carnet"],
        "subject": ["memoire"],
        "identifier": [
            "fonds-test/mouyondzi",
            "https://portail.kimoko.test/p/fonds-test/mouyondzi",
        ],
        "date": ["2026-12-24"],
        "language": ["fr"],
        "format": ["text/html"],
        "rights": ["CC-BY-4.0"],
    }
    assert "creator" not in record.metadata_dc  # no personal data goes out


def test_oai_leaves_out_what_is_unknown():
    document = replace(DOC, doc_type=None, category=None)
    options = replace(OPTIONS, public_description=None)
    assembled = assemble(
        publication_ids=ids_for(text_page(1)),
        organization=ORGANIZATION,
        document=document,
        options=options,
        pages=[text_page(1)],
        validator_names={},
        published_at=AT,
        oai_domain=DOMAIN,
        portal_url=PORTAL,
    )
    metadata = assembled.content.oai_record.metadata_dc
    assert not {"description", "type", "subject"} & set(metadata)


def test_oai_without_licence_has_no_rights():
    record = run(text_page(1), options=replace(OPTIONS, license=None)).content.oai_record
    assert "rights" not in record.metadata_dc


# --- canary (INV-9) ---------------------------------------------------------------------------


def test_no_private_field_reaches_the_content_or_the_keys():
    page_id = uid(0x100)
    kept = source_block(uid(0x101), page_id, 1)
    secret: dict[str, object] = {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": CANARY}]}],
    }
    left = source_block(uid(0x102), page_id, 2, caption=CANARY, text_content=secret)
    result = run(page_input(1, [kept, left], kept=[kept.id]))
    seen = repr(result.content)
    keys = " ".join(k for page in result.pages for k, _ in page.uploads)
    keys += " ".join(r.public_object_key for page in result.pages for r in page.representations)
    for private in (CANARY, str(page_id), str(kept.id), str(left.id), str(DOCUMENT)):
        assert private not in seen
        assert private not in keys


# --- resolve_ids (ADR 0072, decision 1) -------------------------------------------------------

PAGE_A, PAGE_B = uid(0x1A), uid(0x1B)


def test_private_ids_come_first():
    private = PrivateIds(uid(0xC1), {PAGE_A: uid(0xC2)})
    public = PublicIds(uid(0xD1), {1: uid(0xD2), 2: uid(0xD3)})
    resolved = resolve_ids([(PAGE_A, 1), (PAGE_B, 2)], private=private, public=public)
    assert resolved.publication_id == uid(0xC1)
    assert resolved.page_ids[PAGE_A] == uid(0xC2)
    # Another publication in `pub`: its page ids are not borrowed.
    assert resolved.page_ids[PAGE_B] not in {uid(0xD2), uid(0xD3)}


def test_private_and_public_of_the_same_publication_combine():
    private = PrivateIds(uid(0xC1), {PAGE_A: uid(0xC2)})
    public = PublicIds(uid(0xC1), {2: uid(0xD3)})
    resolved = resolve_ids([(PAGE_A, 1), (PAGE_B, 2)], private=private, public=public)
    assert resolved.page_ids == {PAGE_A: uid(0xC2), PAGE_B: uid(0xD3)}


def test_public_ids_are_taken_by_number():
    public = PublicIds(uid(0xD1), {1: uid(0xD2), 2: uid(0xD3)})
    resolved = resolve_ids([(PAGE_A, 2), (PAGE_B, 1)], private=None, public=public)
    assert resolved.publication_id == uid(0xD1)
    assert resolved.page_ids == {PAGE_A: uid(0xD3), PAGE_B: uid(0xD2)}


def test_a_new_page_of_an_existing_publication_gets_a_new_id():
    public = PublicIds(uid(0xD1), {1: uid(0xD2)})
    resolved = resolve_ids([(PAGE_A, 1), (PAGE_B, 7)], private=None, public=public)
    assert resolved.page_ids[PAGE_A] == uid(0xD2)
    assert resolved.page_ids[PAGE_B] not in {uid(0xD1), uid(0xD2)}
    assert resolved.page_ids[PAGE_B].version == 7


def test_without_existing_ids_everything_is_new():
    resolved = resolve_ids([(PAGE_A, 1), (PAGE_B, 2)], private=None, public=None)
    values = {resolved.publication_id, *resolved.page_ids.values()}
    assert len(values) == 3
    assert all(value.version == 7 for value in values)
