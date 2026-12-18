"""What runs in a process of the pool for the conversions (E7.2b, ADR 0048; SEC-07, SEC-09).

The file comes from the parent as bytes; nothing is read from the host and nothing is written to
it. A ZIP is never extracted to disk: its members are read in memory, counted as they are read.
"""

from __future__ import annotations

import zipfile
from io import BytesIO

from kimoko.modules.ingestion.domain.conversion import (
    ZIP_MAX_UNCOMPRESSED,
    ConversionError,
    ImageFile,
    ZipEntry,
    check_zip_entries,
)
from kimoko.modules.ingestion.domain.derivatives import MAX_PIXELS
from kimoko.modules.ingestion.domain.macros import (
    MACRO_ERROR,
    binding_overlap,
    has_macro_part,
    has_script_binding,
    ole_has_macro_entry,
)

__all__ = ["check_image", "check_no_macros", "read_zip_images", "split_pdf"]

_MEDIA_TYPES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "TIFF": "image/tiff",
    "WEBP": "image/webp",
}
_CHUNK = 1024 * 1024


def split_pdf(pdf: bytes, max_pages: int) -> list[bytes]:
    import pypdf
    from pypdf.errors import PyPdfError

    try:
        reader = pypdf.PdfReader(BytesIO(pdf), strict=False)
        if reader.is_encrypted:  # SEC-07: even with an empty user password, it is refused
            raise ConversionError("encrypted")
        count = len(reader.pages)
        if count < 1:
            raise ConversionError("unreadable")
        if count > max_pages:
            raise ConversionError("too_many_pages")
        pages: list[bytes] = []
        for page in reader.pages:
            writer = pypdf.PdfWriter()
            writer.add_page(page)
            out = BytesIO()
            writer.write(out)
            pages.append(out.getvalue())
        return pages
    except ConversionError:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, RecursionError, OSError, AttributeError):
        raise ConversionError("unreadable") from None


def check_image(data: bytes) -> str:
    """The real media type of an image that is one page, or a `ConversionError`: unreadable,
    larger than `MAX_PIXELS` (checked on the header) or a TIFF with several pages."""
    from PIL import Image

    try:
        with Image.open(BytesIO(data)) as image:
            media_type = _MEDIA_TYPES.get(image.format or "")
            if media_type is None:
                raise ConversionError("unreadable")
            width, height = image.size
            if width < 1 or height < 1 or width * height > MAX_PIXELS:
                raise ConversionError("too_large")
            if getattr(image, "n_frames", 1) > 1:  # D4: a multi-page TIFF is refused
                raise ConversionError("multipage_tiff")
            image.load()  # a truncated file fails here, not later in the review
            return media_type
    except ConversionError:
        raise
    except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError):
        raise ConversionError("unreadable") from None


def read_zip_images(archive: bytes, max_pages: int) -> list[ImageFile]:
    try:
        with zipfile.ZipFile(BytesIO(archive)) as zipped:
            infos = zipped.infolist()
            entries = [
                ZipEntry(
                    name=info.filename,
                    compressed_size=info.compress_size,
                    uncompressed_size=info.file_size,
                    is_directory=info.is_dir(),
                    unix_mode=info.external_attr >> 16,
                )
                for info in infos
            ]
            names = check_zip_entries(entries, max_pages=max_pages)
            by_name = {info.filename: info for info in infos}
            images: list[ImageFile] = []
            read_total = 0
            for name in names:
                info = by_name[name]
                if info.flag_bits & 0x1:
                    raise ConversionError("encrypted")
                buffer = BytesIO()
                with zipped.open(info) as member:
                    while chunk := member.read(_CHUNK):
                        buffer.write(chunk)
                        read_total += len(chunk)
                        # The directory can lie about sizes: what is really read is counted.
                        if buffer.tell() > info.file_size or read_total > ZIP_MAX_UNCOMPRESSED:
                            raise ConversionError("zip_ratio")
                data = buffer.getvalue()
                if data[:2] == b"PK":  # an archive in disguise
                    raise ConversionError("zip_nested")
                try:
                    media_type = check_image(data)
                except ConversionError as error:
                    if error.code == "unreadable":
                        raise ConversionError("zip_unsupported_entry") from None
                    raise
                images.append(ImageFile(name, data, media_type))
            return images
    except ConversionError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, RuntimeError, OSError, EOFError):
        raise ConversionError("unreadable") from None


_EVENT_PARTS = ("content.xml", "styles.xml", "settings.xml")
_MAX_OFFICE_ENTRIES = 20_000
_MAX_XML_PART = 256 * 1024 * 1024  # an XML part of an office file larger than this is refused


def check_no_macros(data: bytes) -> None:
    """Raises `ConversionError("macros_present")` if an office file carries a macro (ADR 0049),
    `unreadable` if it is neither a ZIP-based nor a legacy compound file. Nothing is executed."""
    if data.startswith(b"PK"):
        try:
            with zipfile.ZipFile(BytesIO(data)) as archive:
                infos = archive.infolist()
                if len(infos) > _MAX_OFFICE_ENTRIES:
                    raise ConversionError("unreadable")
                if has_macro_part(info.filename for info in infos):
                    raise ConversionError(MACRO_ERROR)
                for info in infos:
                    if info.filename in _EVENT_PARTS and _part_binds_script(archive, info):
                        raise ConversionError(MACRO_ERROR)
        except ConversionError:
            raise
        except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, RuntimeError, OSError):
            raise ConversionError("unreadable") from None
        return
    if ole_has_macro_entry(data):
        raise ConversionError(MACRO_ERROR)
    if not data.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise ConversionError("unreadable")


def _part_binds_script(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bool:
    overlap = binding_overlap()
    carried = b""
    total = 0
    with archive.open(info) as part:
        while chunk := part.read(_CHUNK):
            total += len(chunk)
            if total > _MAX_XML_PART:
                raise ConversionError("too_large")
            if has_script_binding(carried + chunk):
                return True
            carried = chunk[-overlap:]
    return False
