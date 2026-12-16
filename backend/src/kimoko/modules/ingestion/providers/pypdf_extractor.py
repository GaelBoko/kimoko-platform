"""`PdfTextExtractor` with pypdf, in a pool of processes (E6.1b, ADR 0040).

A PDF is untrusted input: parsing it may loop, or allocate without bound. It is read by a separate
process, bounded in number and in time; one that overruns is killed, not abandoned. The same
scheme as the PDF/A renderer (ADR 0029).
"""

from __future__ import annotations

import asyncio
import multiprocessing
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor
from typing import Final

import pypdf

from kimoko.modules.ingestion.domain.pdf_text import ExtractedPdf, PdfTextError
from kimoko.modules.ingestion.providers import _pypdf_worker

__all__ = ["PypdfExtractor"]

DEFAULT_TIMEOUT_SECONDS: Final = 30.0


class PypdfExtractor:
    def __init__(
        self, *, workers: int = 2, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    ) -> None:
        self._workers = workers
        self._timeout = timeout_seconds
        self._pool: ProcessPoolExecutor | None = None

    @property
    def library_version(self) -> str:
        return pypdf.__version__

    def _executor(self) -> ProcessPoolExecutor:
        if self._pool is None:
            # `spawn`: a forked process would inherit the worker's connections and keys.
            self._pool = ProcessPoolExecutor(
                max_workers=self._workers,
                mp_context=multiprocessing.get_context("spawn"),
                max_tasks_per_child=20,  # releases what parsing accumulates
            )
        return self._pool

    def _discard_pool(self) -> None:
        pool, self._pool = self._pool, None
        if pool is None:
            return
        for process in list(getattr(pool, "_processes", {}).values()):
            process.terminate()  # an overrunning extraction must not keep a CPU
        pool.shutdown(wait=False, cancel_futures=True)

    async def extract(self, pdf: bytes, *, max_chars: int) -> ExtractedPdf:
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(self._executor(), _pypdf_worker.extract, pdf, max_chars)
        try:
            return await asyncio.wait_for(future, self._timeout)
        except TimeoutError:
            self._discard_pool()
            raise PdfTextError("timeout") from None
        except BrokenExecutor:
            self._discard_pool()
            raise PdfTextError("unreadable") from None

    def close(self) -> None:
        self._discard_pool()
