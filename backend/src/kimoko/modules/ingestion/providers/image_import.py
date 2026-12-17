"""Images of an import: one image is one page, a ZIP of images is one page per image (E7.2b);
also the macro gate of office files (E7.2c).

`ZipImageReader` plus the check of a single image. Both parse untrusted input with native
libraries, in a process of the pool bounded in time (ADR 0048; SEC-09).
"""

from __future__ import annotations

from typing import Final

from kimoko.modules.ingestion.domain.conversion import ImageFile
from kimoko.modules.ingestion.providers import _conversion_worker
from kimoko.modules.ingestion.providers._spawn_pool import SpawnPool

__all__ = ["ImageImport"]

DEFAULT_TIMEOUT_SECONDS: Final = 300.0


class ImageImport:
    def __init__(self, *, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        self._timeout = timeout_seconds
        self._pool = SpawnPool()

    async def check(self, image: bytes, *, timeout_seconds: float | None = None) -> str:
        """The real media type of an image that is a single page. Raises `ConversionError`."""
        return await self._pool.run(
            _conversion_worker.check_image, image, limit=timeout_seconds or self._timeout
        )

    async def check_no_macros(
        self, office_file: bytes, *, timeout_seconds: float | None = None
    ) -> None:
        """Raises `ConversionError("macros_present")` (ADR 0049)."""
        await self._pool.run(
            _conversion_worker.check_no_macros,
            office_file,
            limit=timeout_seconds or self._timeout,
        )

    async def read(
        self, archive: bytes, *, max_pages: int, timeout_seconds: float | None = None
    ) -> tuple[ImageFile, ...]:
        images = await self._pool.run(
            _conversion_worker.read_zip_images,
            archive,
            max_pages,
            limit=timeout_seconds or self._timeout,
        )
        return tuple(images)

    def close(self) -> None:
        self._pool.close()
