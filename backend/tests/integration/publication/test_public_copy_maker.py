"""`PublicCopyMaker` with its real pool of `spawn`ed processes (E11.2c1; R16; INV-11; ADR 0069)."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from datetime import date
from io import BytesIO
from uuid import UUID

import pytest
import pytest_asyncio
from PIL import Image

from kimoko.modules.publication.domain.copy_files import PublicCopyError, PublicFileKind
from kimoko.modules.publication.domain.inspection import inspect
from kimoko.modules.publication.providers.public_copy_maker import PublicCopyMaker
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
