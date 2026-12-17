"""Conversion of an imported file into pages (E7.2c; R11; ADR 0048, 0049).

Run by `worker-ingest` for `ImportUploaded`. The original (clean, encrypted with the key of the
organisation) is read and its hash checked, then, by its verified type:

- office document: refused if it carries a macro (`macros_present`), converted to PDF by
  LibreOffice, then split;
- PDF: split (a PDF protected by a password is refused);
- image: one page (a multi-page TIFF is refused);
- ZIP of images: one page per image, in natural order (SEC-09).

Each page gets a thumbnail. Everything is made in memory FIRST: a file that cannot be converted
leaves nothing stored. Then the pages (`working`, role `import_rendition`) and thumbnails
(`derivatives`, role `thumbnail`) are written encrypted with the key of the organisation, under
content-addressed keys, so that a job run again finds them and writes nothing twice. The files
are declared `clean`: they come from a file that already was. The original is never touched.

A file that cannot be converted raises `ConversionError` (a stable code, no content): the caller
turns it into `ImportConversionFailed`. A store or key service that cannot be reached raises
`RuntimeError`: the job fails and is retried.
"""

from __future__ import annotations

import contextlib
import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import KimokoError
from kimoko.modules.identity.api import organization_settings
from kimoko.modules.ingestion.domain import derivatives
from kimoko.modules.ingestion.domain.conversion import (
    ConversionError,
    ConversionKind,
    ConversionLimits,
    ImageImporter,
    OfficeConverter,
    PdfSplitter,
    plan_for,
)
from kimoko.modules.ingestion.domain.derivatives import DerivativeError, DerivativeMaker
from kimoko.modules.storage.api import (
    Bucket,
    FileRole,
    FileService,
    FixityService,
    KeyProvider,
    ObjectExistsError,
    ObjectStore,
    OrganizationKeys,
    ScanState,
    content_key,
    encrypt_stream,
    encrypted_size,
    object_context,
)

__all__ = ["ORIGINAL_UNAVAILABLE", "ConvertedImport", "ImportConversion"]

ORIGINAL_UNAVAILABLE = "original_unavailable"
_EXTENSIONS = {
    "application/pdf": "pdf",
    "application/zip": "zip",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/tiff": "tif",
    "image/webp": "webp",
}


@dataclass(frozen=True, slots=True)
class ConvertedImport:
    rendition_file_id: UUID
    conversion_engine: str
    page_rendition_file_ids: tuple[UUID, ...]
    page_preview_file_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class _Page:
    data: bytes
    media_type: str
    thumbnail: bytes


class ImportConversion:
    def __init__(
        self,
        *,
        office: OfficeConverter,
        splitter: PdfSplitter,
        images: ImageImporter,
        maker: DerivativeMaker,
        store: ObjectStore,
        provider: KeyProvider,
    ) -> None:
        self._office = office
        self._splitter = splitter
        self._images = images
        self._maker = maker
        self._store = store
        self._files = FileService(store)
        self._keys = OrganizationKeys(provider)
        self._fixity = FixityService(store, self._keys)

    async def convert(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        *,
        imported_file_id: UUID,
        original_file_id: UUID,
        original_format: str,
    ) -> ConvertedImport:
        kind = plan_for(original_format)  # `unsupported`: nothing is read for a type we refuse
        limits = ConversionLimits.from_settings(await organization_settings(uow, organization_id))
        original = await self._read_original(uow, organization_id, original_file_id)
        pdf: bytes | None = None
        tools: list[str] = []
        if kind is ConversionKind.OFFICE:
            await self._images.check_no_macros(original, timeout_seconds=limits.timeout_seconds)
            pdf = await self._office.to_pdf(
                original, original_format, timeout_seconds=limits.timeout_seconds
            )
            tools.append(f"libreoffice-{await self._office.version()}")
        pages = await self._pages(kind, pdf if pdf is not None else original, limits)
        pillow, pdfium = await self._maker.library_versions()
        if kind in (ConversionKind.OFFICE, ConversionKind.PDF):
            tools += [f"pypdf-{self._splitter.library_version}", f"pypdfium2-{pdfium}"]
        tools.append(f"pillow-{pillow}")

        # Everything is converted: only now is anything written.
        rendition = await self._put(
            uow,
            organization_id,
            imported_file_id,
            pdf if pdf is not None else original,
            "application/pdf" if pdf is not None else original_format,
            FileRole.IMPORT_RENDITION,
            Bucket.WORKING,
        )
        page_files: list[UUID] = []
        preview_files: list[UUID] = []
        for page in pages:
            page_files.append(
                await self._put(
                    uow,
                    organization_id,
                    imported_file_id,
                    page.data,
                    page.media_type,
                    FileRole.IMPORT_RENDITION,
                    Bucket.WORKING,
                )
            )
            preview_files.append(
                await self._put(
                    uow,
                    organization_id,
                    imported_file_id,
                    page.thumbnail,
                    derivatives.MEDIA_TYPE,
                    FileRole.THUMBNAIL,
                    Bucket.DERIVATIVES,
                )
            )
        return ConvertedImport(
            rendition, " + ".join(tools), tuple(page_files), tuple(preview_files)
        )

    # --- Reading and converting ------------------------------------------------------------

    async def _read_original(self, uow: UnitOfWork, organization_id: UUID, file_id: UUID) -> bytes:
        try:
            result = await self._fixity.examine(uow, organization_id, file_id, keep_content=True)
        except KimokoError:  # unknown, purged or of another organisation: not ours to convert
            raise ConversionError(ORIGINAL_UNAVAILABLE) from None
        if result.outcome == "error":
            raise RuntimeError("the original cannot be read now: the job is retried")
        if not result.ok or result.content is None:
            raise ConversionError(ORIGINAL_UNAVAILABLE)  # altered, missing or unreadable
        return result.content

    async def _pages(
        self,
        kind: ConversionKind,
        source: bytes,
        limits: ConversionLimits,
    ) -> list[_Page]:
        timeout = limits.timeout_seconds
        if kind in (ConversionKind.OFFICE, ConversionKind.PDF):
            parts = await self._splitter.split(
                source, max_pages=limits.max_pages, timeout_seconds=timeout
            )
            return [
                _Page(part, "application/pdf", await self._thumbnail(part, pdf=True))
                for part in parts
            ]
        if kind is ConversionKind.IMAGE:
            media_type = await self._images.check(source, timeout_seconds=timeout)
            return [_Page(source, media_type, await self._thumbnail(source, pdf=False))]
        found = await self._images.read(source, max_pages=limits.max_pages, timeout_seconds=timeout)
        return [
            _Page(image.data, image.media_type, await self._thumbnail(image.data, pdf=False))
            for image in found
        ]

    async def _thumbnail(self, data: bytes, *, pdf: bool) -> bytes:
        try:
            made = (
                await self._maker.from_pdf(data, max_pixels=derivatives.MAX_PIXELS)
                if pdf
                else await self._maker.from_image(data, max_pixels=derivatives.MAX_PIXELS)
            )
        except DerivativeError as error:
            raise ConversionError(error.code) from None
        for derivative in made:
            if derivative.kind is derivatives.DerivativeKind.THUMBNAIL:
                return derivative.data
        raise ConversionError("unreadable")

    # --- Writing ---------------------------------------------------------------------------

    async def _put(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        imported_file_id: UUID,
        data: bytes,
        media_type: str,
        role: FileRole,
        bucket: Bucket,
    ) -> UUID:
        extension = "webp" if role is FileRole.THUMBNAIL else _EXTENSIONS[media_type]
        sha256 = hashlib.sha256(data).hexdigest()
        key = content_key(
            organization_id, imported_file_id, role=role, sha256=sha256, extension=extension
        )
        await self._files.hold(uow, organization_id, bucket, key)
        dek = await self._keys.dek(uow, organization_id)
        with contextlib.suppress(ObjectExistsError):  # content-addressed: already stored
            await self._store.put_stream(
                bucket,
                key,
                encrypt_stream(dek, _chunks(data), context=object_context(bucket, key)),
                content_type="application/octet-stream",
            )
        record = await self._files.record(
            uow,
            organization_id,
            bucket=bucket,
            key=key,
            role=role,
            media_type=media_type,
            size_bytes=encrypted_size(len(data)),
            sha256=sha256,
            encryption="org_dek",
            created_by=None,
        )
        if record.scan_state is not ScanState.CLEAN:
            await self._files.set_scan_state(uow, organization_id, record.id, ScanState.CLEAN)
        return record.id


async def _chunks(data: bytes) -> AsyncIterator[bytes]:
    yield data
