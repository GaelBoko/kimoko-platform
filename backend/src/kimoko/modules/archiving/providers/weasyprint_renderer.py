"""`PdfaRenderer` with WeasyPrint, in a pool of processes (ADR 0029).

WeasyPrint is CPU-bound and holds the GIL: rendering in the event loop would stall the API. A page
is rendered by a separate process, bounded in number and in time (`PREVIEW_TIMEOUT` past 10 s,
API_SPECIFICATION.md §9.1). A render that overruns is killed, not abandoned.
"""

from __future__ import annotations

import asyncio
import multiprocessing
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor
from typing import Final

from kimoko.modules.archiving.domain.page_html import build_html, resource_url
from kimoko.modules.archiving.domain.rendition import (
    PageLabels,
    Rendition,
    RenditionError,
    RenditionPage,
)
from kimoko.modules.archiving.providers import _weasyprint_worker

__all__ = ["WeasyPrintRenderer"]

DEFAULT_TIMEOUT_SECONDS: Final = 10.0
_WARM_UP_PAGE: Final = (
    '<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>-</title></head>'
    "<body><p>Éé ɔ́ الذاكرة Память</p></body></html>"
)


class WeasyPrintRenderer:
    def __init__(
        self, *, workers: int = 2, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    ) -> None:
        self._workers = workers
        self._timeout = timeout_seconds
        self._pool: ProcessPoolExecutor | None = None

    def _executor(self) -> ProcessPoolExecutor:
        if self._pool is None:
            # `spawn`: a forked process would inherit the API's connections and keys.
            self._pool = ProcessPoolExecutor(
                max_workers=self._workers,
                mp_context=multiprocessing.get_context("spawn"),
                max_tasks_per_child=50,  # releases what Pango and the fonts accumulate
            )
        return self._pool

    def _discard_pool(self) -> None:
        pool, self._pool = self._pool, None
        if pool is None:
            return
        for process in list(getattr(pool, "_processes", {}).values()):
            process.terminate()  # an overrunning render must not keep a CPU
        pool.shutdown(wait=False, cancel_futures=True)

    async def render(self, page: RenditionPage, labels: PageLabels) -> bytes:
        return (await self.render_counted(page, labels)).pdf

    async def render_counted(self, page: RenditionPage, labels: PageLabels) -> Rendition:
        html = build_html(page, labels)
        images = {
            resource_url(block.position): (block.file.content, block.file.media_type)
            for block in page.blocks
            if block.type == "image" and block.file is not None
        }
        attachments = [
            (f"{block.file.sha256[:16]}.pdf", block.caption or "", block.file.content)
            for block in page.blocks
            if block.type == "pdf" and block.file is not None
        ]
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(
            self._executor(), _weasyprint_worker.render, html, images, attachments
        )
        try:
            pdf, page_count = await asyncio.wait_for(future, self._timeout)
            return Rendition(pdf, page_count)
        except TimeoutError:
            self._discard_pool()
            raise RenditionError("timeout") from None
        except BrokenExecutor:
            self._discard_pool()
            raise RenditionError("render_failed") from None

    async def warm_up(self) -> None:
        """Start every process and build the font cache before the first real preview: a cold
        render takes 4 to 8 s, most of the 10 s a person waits for (`PREVIEW_TIMEOUT`)."""
        loop = asyncio.get_running_loop()
        executor = self._executor()
        await asyncio.gather(
            *(
                loop.run_in_executor(executor, _weasyprint_worker.render, _WARM_UP_PAGE, {}, [])
                for _ in range(self._workers)
            )
        )

    def close(self) -> None:
        self._discard_pool()
