"""The files of a public copy, made from the bytes of an archived page (E11.2c1; R16; ADR 0069).

- `whole_page`: the PDF/A of the page, decrypted by the caller, cleaned (`_copy_worker.clean_pdf`),
  and the thumbnail of its first page (`ingestion.api.WebpDerivatives`, ADR 0043).
- `image_block`: the thumbnail and the light copy of an image, re-encoded from its pixels only (no
  EXIF, no GPS, no colour profile); the light copy always exists for the public (never enlarged).

Every file made goes through `require_clean` before it is returned: no file leaves without its
replayed checks `passed` (INV-11). Nothing is written here: storing in the bucket `public` is the
publisher's (E11.3).

E11.2c2 (ADR 0070):

- `partial_page`: the page rendered again with its kept blocks only and the mention
  « Extrait — blocs publiés » (`archiving.api.WeasyPrintRenderer`), then cleaned like a whole page
  (the attached PDF of the blocks, the XMP and the properties of the PDF/A go), and its thumbnail.
- `pdf_block`: the PDF of a kept block, cleaned, published apart, and its thumbnail.
- `text_files`: the public text and the word positions of a `PageCopy` (E11.2b).
"""

from __future__ import annotations

import asyncio
import json
import multiprocessing
from collections.abc import Awaitable
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor
from datetime import date
from typing import Final
from uuid import UUID

from kimoko.modules.archiving.api import (
    PageLabels,
    RenditionError,
    RenditionPage,
    WeasyPrintRenderer,
)
from kimoko.modules.ingestion.api import (
    MAX_PIXELS,
    Derivative,
    DerivativeError,
    DerivativeKind,
    WebpDerivatives,
)
from kimoko.modules.publication.domain.copy_files import (
    TEXT_MEDIA_TYPES,
    PublicCopyError,
    PublicFile,
    PublicFileKind,
    require_clean,
)
from kimoko.modules.publication.domain.public_copy import PageCopy
from kimoko.modules.publication.providers import _copy_worker

__all__ = ["PublicCopyMaker"]

DEFAULT_TIMEOUT_SECONDS: Final = 120.0
_PDF: Final = "application/pdf"
_KINDS: Final = {
    DerivativeKind.THUMBNAIL: PublicFileKind.THUMBNAIL,
    DerivativeKind.LIGHT_COPY: PublicFileKind.LIGHT_COPY,
}


def _positions_json(positions: dict[str, object]) -> bytes:
    """Sorted, compact, stable: as ingestion writes its positions (ADR 0041). Not the canonical
    JSON of `core.hashing`, which refuses the decimal seconds of a transcription (ADR 0042)."""
    return json.dumps(
        positions, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False
    ).encode("utf-8")


class PublicCopyMaker:
    def __init__(
        self,
        derivatives: WebpDerivatives | None = None,
        renderer: WeasyPrintRenderer | None = None,
        *,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._derivatives = derivatives or WebpDerivatives(timeout_seconds=timeout_seconds)
        # Not the 10 s of the preview (ADR 0029): a worker job; the first render loads the fonts.
        self._renderer = renderer or WeasyPrintRenderer(workers=1, timeout_seconds=timeout_seconds)
        self._timeout = timeout_seconds
        self._pool: ProcessPoolExecutor | None = None

    async def whole_page(
        self, page_id: UUID, archived_pdf: bytes, *, today: date
    ) -> tuple[PublicFile, ...]:
        """The cleaned copy of a whole page (`reused_archival_file`, R16) and its thumbnail."""
        return await self._pdf(page_id, archived_pdf, None, today=today, reused=True)

    async def _pdf(
        self, page_id: UUID, pdf: bytes, block_id: UUID | None, *, today: date, reused: bool
    ) -> tuple[PublicFile, ...]:
        cleaned, pages = await self._clean(pdf)
        thumbnails = await self._reduce(self._derivatives.from_pdf(cleaned, max_pixels=MAX_PIXELS))
        files = (
            PublicFile.of(
                PublicFileKind.PUBLIC_COPY,
                cleaned,
                _PDF,
                block_id=block_id,
                page_count=pages,
                reused_archival_file=reused,
            ),
            *(self._file(made, block_id) for made in thumbnails),
        )
        require_clean(page_id, files, today)
        return files

    async def image_block(
        self, page_id: UUID, block_id: UUID, image: bytes, *, today: date
    ) -> tuple[PublicFile, ...]:
        """The thumbnail and the light copy of an image block."""
        made = await self._reduce(
            self._derivatives.from_image(image, max_pixels=MAX_PIXELS, always_light=True)
        )
        files = tuple(self._file(derivative, block_id) for derivative in made)
        require_clean(page_id, files, today)
        return files

    async def partial_page(
        self, page_id: UUID, page: RenditionPage, labels: PageLabels, *, today: date
    ) -> tuple[PublicFile, ...]:
        """The partial copy « Extrait — blocs publiés » of a page and its thumbnail. `page` holds
        the kept blocks only and the mention (`excerpt`); a page without it is refused."""
        if not page.excerpt:
            raise ValueError("a partial copy shows its mention")
        try:
            rendered = await self._renderer.render(page, labels)
        except RenditionError as error:
            raise PublicCopyError(error.code) from None
        return await self._pdf(page_id, rendered, None, today=today, reused=False)

    async def pdf_block(
        self, page_id: UUID, block_id: UUID, pdf: bytes, *, today: date
    ) -> tuple[PublicFile, ...]:
        """The cleaned PDF of a block, published apart, and its thumbnail."""
        return await self._pdf(page_id, pdf, block_id, today=today, reused=False)

    @staticmethod
    def text_files(page_id: UUID, copy: PageCopy, *, today: date) -> tuple[PublicFile, ...]:
        """The public text, and the word positions when there are some."""
        files = [
            PublicFile.of(
                PublicFileKind.PUBLIC_TEXT,
                copy.public_text.encode("utf-8"),
                TEXT_MEDIA_TYPES[PublicFileKind.PUBLIC_TEXT],
            )
        ]
        if copy.word_positions is not None:
            files.append(
                PublicFile.of(
                    PublicFileKind.WORD_POSITIONS,
                    _positions_json(copy.word_positions),
                    TEXT_MEDIA_TYPES[PublicFileKind.WORD_POSITIONS],
                )
            )
        require_clean(page_id, files, today)
        return tuple(files)

    def close(self) -> None:
        self._discard_pool()
        self._derivatives.close()
        self._renderer.close()

    @staticmethod
    def _file(made: Derivative, block_id: UUID | None) -> PublicFile:
        return PublicFile.of(_KINDS[made.kind], made.data, made.media_type, block_id=block_id)

    @staticmethod
    async def _reduce(making: Awaitable[tuple[Derivative, ...]]) -> tuple[Derivative, ...]:
        try:
            return await making
        except DerivativeError as error:
            raise PublicCopyError(error.code) from None

    async def _clean(self, pdf: bytes) -> tuple[bytes, int]:
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(self._executor(), _copy_worker.clean_pdf, pdf)
        try:
            return await asyncio.wait_for(future, self._timeout)
        except TimeoutError:
            self._discard_pool()
            raise PublicCopyError("timeout") from None
        except BrokenExecutor:
            self._discard_pool()
            raise PublicCopyError("unreadable") from None
        except _copy_worker.CopyWorkerError as error:
            raise PublicCopyError(error.code) from None

    def _executor(self) -> ProcessPoolExecutor:
        if self._pool is None:
            # `spawn`: a forked process would inherit the worker's connections and keys.
            self._pool = ProcessPoolExecutor(
                max_workers=1,
                mp_context=multiprocessing.get_context("spawn"),
                max_tasks_per_child=20,
            )
        return self._pool

    def _discard_pool(self) -> None:
        pool, self._pool = self._pool, None
        if pool is None:
            return
        for process in list(getattr(pool, "_processes", {}).values()):
            process.terminate()  # an overrunning job must not keep a CPU
        pool.shutdown(wait=False, cancel_futures=True)
