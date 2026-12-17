"""The real LibreOffice, in the image of `worker-ingest` (E7.2b; ADR 0048).

`@pytest.mark.slow`, and only where LibreOffice and its hardened profile are installed (the image
has them). A document is converted, split in pages and reduced to a thumbnail, as E7.2c will do.
"""

from __future__ import annotations

import shutil
import zipfile
from io import BytesIO
from pathlib import Path

import pytest

from kimoko.modules.ingestion.providers.libreoffice_converter import (
    DEFAULT_PROFILE,
    LibreOfficeConverter,
)
from kimoko.modules.ingestion.providers.pypdf_splitter import PypdfSplitter
from kimoko.modules.ingestion.providers.webp_derivatives import WebpDerivatives

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        shutil.which("soffice") is None or not Path(DEFAULT_PROFILE).is_dir(),
        reason="libreoffice or its profile is not installed",
    ),
]

ODT = "application/vnd.oasis.opendocument.text"
_NS = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
    'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
    'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"'
)


def _odt(pages: int) -> bytes:
    body = "".join(
        f'<text:p text:style-name="Break">Page {n + 1} : Élise a décidé près de la rivière.'
        "</text:p>"
        for n in range(pages)
    )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<office:document-content {_NS} office:version="1.3">'
        '<office:automatic-styles><style:style style:name="Break" style:family="paragraph">'
        '<style:paragraph-properties fo:break-before="page"/></style:style>'
        "</office:automatic-styles>"
        f"<office:body><office:text>{body}</office:text></office:body></office:document-content>"
    )
    manifest = (
        f'<?xml version="1.0" encoding="UTF-8"?><manifest:manifest {_NS} manifest:version="1.3">'
        f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{ODT}"/>'
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
        "</manifest:manifest>"
    )
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(zipfile.ZipInfo("mimetype"), ODT)
        archive.writestr("content.xml", content)
        archive.writestr("META-INF/manifest.xml", manifest)
    return buffer.getvalue()


async def test_a_document_becomes_pdf_pages_and_thumbnails():
    converter = LibreOfficeConverter()
    splitter = PypdfSplitter()
    derivatives = WebpDerivatives()
    try:
        assert (await converter.version()).startswith("7.")
        pdf = await converter.to_pdf(_odt(3), ODT, timeout_seconds=120)
        pages = await splitter.split(pdf, max_pages=10)
        assert len(pages) == 3
        thumbnail = (await derivatives.from_pdf(pages[1], max_pixels=50_000_000))[0]
        assert thumbnail.data.startswith(b"RIFF")
        import pypdf

        text = pypdf.PdfReader(BytesIO(pages[1])).pages[0].extract_text()
        assert "Page 2" in text
        assert "Élise" in text  # accents survive the conversion
    finally:
        splitter.close()
        derivatives.close()
