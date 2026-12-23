"""`PublicCopyMaker` with its real pool of `spawn`ed processes (E11.2c1, E11.2c2; R16; INV-11;
ADR 0069, 0070)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import AsyncIterator
from datetime import date
from io import BytesIO
from uuid import UUID

import pytest
import pytest_asyncio
from PIL import Image
from pypdf import PdfReader

from kimoko.modules.archiving.api import (
    PageLabels,
    RenditionBlock,
    RenditionError,
    RenditionFile,
    RenditionPage,
)
from kimoko.modules.publication.domain.copy_files import PublicCopyError, PublicFileKind
from kimoko.modules.publication.domain.inspection import inspect
from kimoko.modules.publication.domain.public_copy import (
    CopyBlock,
    CopyPage,
    PageCopy,
    select_page_copy,
)
from kimoko.modules.publication.providers.public_copy_maker import PublicCopyMaker
from kimoko.modules.publication.services.copy_labels import public_copy_labels
from tests.fixtures.dirty_files import CANARY, dirty_pdf, exif_jpeg

PAGE = UUID(int=1)
BLOCK = UUID(int=2)
TODAY = date(2026, 12, 23)


@pytest_asyncio.fixture
async def maker() -> AsyncIterator[PublicCopyMaker]:
    made = PublicCopyMaker(timeout_seconds=60)
    try:
        yield made
    finally:
        made.close()


def _clean(data: bytes) -> bool:
    found = inspect(data)
    return found.readable and not found.active_content and not found.hidden_metadata


async def test_a_whole_page_gives_its_cleaned_copy_and_a_thumbnail(maker: PublicCopyMaker) -> None:
    files = await maker.whole_page(PAGE, dirty_pdf(pages=2), today=TODAY)
    assert [f.kind for f in files] == [PublicFileKind.PUBLIC_COPY, PublicFileKind.THUMBNAIL]
    copy, thumbnail = files
    assert (copy.media_type, copy.page_count, copy.reused_archival_file) == (
        "application/pdf",
        2,
        True,
    )
    assert (thumbnail.media_type, thumbnail.reused_archival_file) == ("image/webp", False)
    for made in files:
        assert made.block_id is None
        assert made.sha256 == hashlib.sha256(made.data).hexdigest()
        assert _clean(made.data)
        assert CANARY.encode() not in made.data
    assert max(Image.open(BytesIO(thumbnail.data)).size) == 320


async def test_an_image_block_gives_a_thumbnail_and_a_light_copy(maker: PublicCopyMaker) -> None:
    files = await maker.image_block(PAGE, BLOCK, exif_jpeg(800, 600), today=TODAY)
    assert [f.kind for f in files] == [PublicFileKind.THUMBNAIL, PublicFileKind.LIGHT_COPY]
    for made in files:
        assert (made.block_id, made.media_type) == (BLOCK, "image/webp")
        assert _clean(made.data)
        assert CANARY.encode() not in made.data
    assert Image.open(BytesIO(files[1].data)).size == (800, 600)  # never enlarged


@pytest.mark.parametrize("data", [b"not a pdf at all", b""])
async def test_an_unreadable_pdf_has_no_copy(maker: PublicCopyMaker, data: bytes) -> None:
    with pytest.raises(PublicCopyError) as caught:
        await maker.whole_page(PAGE, data, today=TODAY)
    assert caught.value.code == "unreadable"


async def test_an_unreadable_image_has_no_copy(maker: PublicCopyMaker) -> None:
    with pytest.raises(PublicCopyError) as caught:
        await maker.image_block(PAGE, BLOCK, b"not an image", today=TODAY)
    assert caught.value.code == "unreadable"


def _weasyprint_available() -> bool:
    try:
        import weasyprint  # noqa: F401
    except (ImportError, OSError):  # Pango missing: the renderer only runs in the image
        return False
    return True


@pytest.mark.skipif(not _weasyprint_available(), reason="WeasyPrint needs Pango (image only)")
async def test_a_real_pdfa_3b_with_an_attached_pdf_is_cleaned(maker: PublicCopyMaker) -> None:
    from kimoko.modules.archiving.api import WeasyPrintRenderer
    from kimoko.modules.archiving.domain.rendition import (
        PageLabels,
        RenditionBlock,
        RenditionFile,
        RenditionPage,
    )
    from tests.fixtures.dirty_files import plain_pdf

    attached = plain_pdf()
    page = RenditionPage(
        title="Le marché fictif",
        language="fr",
        date_start=date(1958, 3, 12),
        date_end=None,
        date_precision="day",
        author_label="Collecte fictive",
        section_label=None,
        blocks=(
            RenditionBlock(
                1,
                "pdf",
                "fr",
                "Rapport",
                file=RenditionFile(
                    "application/pdf",
                    hashlib.sha256(attached).hexdigest(),
                    len(attached),
                    attached,
                ),
            ),
        ),
    )
    labels = PageLabels(
        undated="Non datée",
        pdf_attached="Fichier PDF joint à cette page",
        audio_file="Fichier audio",
        sha256="Empreinte SHA-256",
        media_type="Type de fichier",
        size="Taille en octets",
    )
    renderer = WeasyPrintRenderer(workers=1)
    try:
        pdfa = await renderer.render(page, labels)
    finally:
        renderer.close()
    assert inspect(pdfa).hidden_metadata.get("attachments")
    files = await maker.whole_page(PAGE, pdfa, today=TODAY)
    copy = files[0]
    assert copy.reused_archival_file
    assert _clean(copy.data)
    assert b"/EmbeddedFile" not in copy.data


# E11.2c2 (ADR 0070): the PDF of a block, the text files and the partial copy.


async def test_the_pdf_of_a_block_is_cleaned_and_published_apart(maker: PublicCopyMaker) -> None:
    files = await maker.pdf_block(PAGE, BLOCK, dirty_pdf(pages=3), today=TODAY)
    assert [f.kind for f in files] == [PublicFileKind.PUBLIC_COPY, PublicFileKind.THUMBNAIL]
    copy, thumbnail = files
    assert (copy.media_type, copy.page_count, copy.reused_archival_file) == (
        "application/pdf",
        3,
        False,
    )
    assert thumbnail.media_type == "image/webp"
    for made in files:
        assert made.block_id == BLOCK
        assert _clean(made.data)
        assert CANARY.encode() not in made.data


_PIXEL_POSITIONS: dict[str, object] = {
    "unit": "pixel",
    "pages": [
        {
            "page": 1,
            "width": 100,
            "height": 50,
            "words": [{"t": "Texte", "o": 0, "b": [1, 2, 3, 4]}],
        }
    ],
}
_SECOND_POSITIONS: dict[str, object] = {
    "unit": "second",
    "words": [{"t": "Texte", "o": 0, "s": 0.0, "e": 0.4}],
}
_POSITIONS: dict[str, dict[str, object] | None] = {
    "none": None,
    "pixel": _PIXEL_POSITIONS,
    "second": _SECOND_POSITIONS,  # a transcription: seconds are decimals (ADR 0042)
}


def _page_copy(unit: str) -> PageCopy:
    positions = _POSITIONS[unit]
    page = CopyPage(
        UUID(int=9),
        4,
        "archived",
        (
            CopyBlock(UUID(int=11), 1, "image", "none", 1, "Texte public", positions),
            CopyBlock(UUID(int=12), 2, "text", "none", 0, CANARY, positions),
        ),
    )
    copy = select_page_copy(page, {UUID(int=11)})
    assert copy is not None
    return copy


@pytest.mark.parametrize("unit", ["none", "pixel", "second"])
def test_the_text_files_of_a_page_copy(unit: str) -> None:
    copy = _page_copy(unit)
    files = PublicCopyMaker.text_files(PAGE, copy, today=TODAY)
    text = files[0]
    assert (text.kind, text.media_type, text.data) == (
        PublicFileKind.PUBLIC_TEXT,
        "text/plain; charset=utf-8",
        b"Texte public",
    )
    if copy.word_positions is None:
        assert len(files) == 1
    else:
        assert len(files) == 2
        positions = files[1]
        assert positions.kind is PublicFileKind.WORD_POSITIONS
        assert positions.media_type == "application/json"
        assert json.loads(positions.data) == copy.word_positions
        # Sorted and compact, as ingestion writes its positions; decimal seconds included.
        assert positions.data == json.dumps(
            copy.word_positions, ensure_ascii=False, separators=(",", ":"), sort_keys=True
        ).encode("utf-8")
    for made in files:
        assert made.block_id is None
        assert CANARY.encode() not in made.data


def _rendition_page(*, excerpt: str | None, blocks: tuple[RenditionBlock, ...]) -> RenditionPage:
    return RenditionPage(
        title="Le marché fictif",
        language="fr",
        date_start=date(1958, 3, 12),
        date_end=None,
        date_precision="day",
        author_label="Collecte fictive",
        section_label=None,
        blocks=blocks,
        excerpt=excerpt,
    )


def _text_block(text: str, position: int = 1) -> RenditionBlock:
    document = {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}],
    }
    return RenditionBlock(position, "text", "fr", text_content=document)


async def test_a_partial_copy_without_its_mention_is_refused(maker: PublicCopyMaker) -> None:
    labels, _ = public_copy_labels("fr")
    for excerpt in (None, ""):
        with pytest.raises(ValueError, match="mention"):
            await maker.partial_page(
                PAGE,
                _rendition_page(excerpt=excerpt, blocks=(_text_block("Texte public"),)),
                labels,
                today=TODAY,
            )


class _OverrunningRenderer:
    async def render(self, page: RenditionPage, labels: PageLabels) -> bytes:
        raise RenditionError("timeout")

    def close(self) -> None:
        pass


async def test_a_render_that_overruns_gives_no_copy() -> None:
    made = PublicCopyMaker(renderer=_OverrunningRenderer(), timeout_seconds=60)  # type: ignore[arg-type]
    labels, excerpt = public_copy_labels("fr")
    try:
        with pytest.raises(PublicCopyError) as raised:
            await made.partial_page(
                PAGE,
                _rendition_page(excerpt=excerpt, blocks=(_text_block("Texte public"),)),
                labels,
                today=TODAY,
            )
    finally:
        made.close()
    assert raised.value.code == "timeout"


@pytest.mark.skipif(not _weasyprint_available(), reason="WeasyPrint needs Pango (image only)")
async def test_a_partial_copy_shows_its_mention_and_the_kept_blocks_only(
    maker: PublicCopyMaker,
) -> None:
    from tests.fixtures.dirty_files import plain_pdf

    labels, excerpt = public_copy_labels("fr")
    attached = plain_pdf()
    # The excluded block (holding the canary) is not passed to the render: only the kept ones are.
    page = _rendition_page(
        excerpt=excerpt,
        blocks=(
            _text_block("Texte public du marché"),
            RenditionBlock(
                3,
                "pdf",
                "fr",
                "Rapport",
                file=RenditionFile(
                    "application/pdf",
                    hashlib.sha256(attached).hexdigest(),
                    len(attached),
                    attached,
                ),
            ),
        ),
    )
    files = await maker.partial_page(PAGE, page, labels, today=TODAY)
    assert [f.kind for f in files] == [PublicFileKind.PUBLIC_COPY, PublicFileKind.THUMBNAIL]
    copy = files[0]
    assert not copy.reused_archival_file
    for made in files:
        assert made.block_id is None
        assert _clean(made.data)
        assert CANARY.encode() not in made.data
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(copy.data)).pages)
    assert excerpt in text
    assert "Texte public du marché" in text
