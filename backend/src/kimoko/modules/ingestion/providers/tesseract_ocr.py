"""`OcrEngine` with Tesseract, French (E6.1c, ADR 0041).

Two kinds of process, both bounded in time and killed if they overrun:
- a pool of `spawn`ed processes decodes the image or renders the PDF (`_ocr_worker`), the same
  scheme as the text of a PDF (ADR 0040);
- `tesseract` itself, one process per page, fed on its standard input, asked for hOCR.

The container of `worker-ingest` has no outbound network (CLAUDE.md §10.3); nothing here needs one.
"""

from __future__ import annotations

import asyncio
import multiprocessing
import os
import re
import subprocess
from collections.abc import Callable
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor
from typing import Final

from kimoko.modules.ingestion.domain.ocr import OcrError, OcrOutcome, OcrPage, parse_hocr
from kimoko.modules.ingestion.providers import _ocr_worker

__all__ = ["TesseractOcr"]

DEFAULT_PREPARE_TIMEOUT_SECONDS: Final = 120.0
DEFAULT_PAGE_TIMEOUT_SECONDS: Final = 120.0
LANGUAGE: Final = "fra"
_VERSION: Final = re.compile(r"^tesseract\s+v?(\S+)", re.MULTILINE)


class TesseractOcr:
    def __init__(
        self,
        *,
        binary: str = "tesseract",
        workers: int = 1,
        prepare_timeout_seconds: float = DEFAULT_PREPARE_TIMEOUT_SECONDS,
        page_timeout_seconds: float = DEFAULT_PAGE_TIMEOUT_SECONDS,
    ) -> None:
        self._binary = binary
        self._workers = workers
        self._prepare_timeout = prepare_timeout_seconds
        self._page_timeout = page_timeout_seconds
        self._pool: ProcessPoolExecutor | None = None
        self._version: str | None = None

    # --- Engine ----------------------------------------------------------------------------

    async def version(self) -> str:
        if self._version is None:
            try:
                output = await self._run(["--version"], None, limit=30.0)
                languages = await self._run(["--list-langs"], None, limit=30.0)
            except OcrError:
                raise RuntimeError("tesseract is not usable: it does not answer") from None
            found = _VERSION.search(output.decode("utf-8", "replace"))
            if found is None or LANGUAGE not in languages.decode("utf-8", "replace").split():
                raise RuntimeError(f"tesseract is not usable: language {LANGUAGE} is missing")
            self._version = found[1]
        return self._version

    async def recognize_image(self, image: bytes, *, max_pixels: int) -> OcrOutcome:
        png = await self._prepare(_ocr_worker.prepare_image, image, max_pixels)
        return OcrOutcome(await self._read([png]), 1)

    async def recognize_pdf(self, pdf: bytes, *, max_pages: int, max_pixels: int) -> OcrOutcome:
        pngs, count = await self._prepare(_ocr_worker.render_pdf, pdf, max_pages, max_pixels)
        return OcrOutcome(await self._read(pngs), count)

    def close(self) -> None:
        self._discard_pool()

    # --- Processes -------------------------------------------------------------------------

    def _executor(self) -> ProcessPoolExecutor:
        if self._pool is None:
            # `spawn`: a forked process would inherit the worker's connections and keys.
            self._pool = ProcessPoolExecutor(
                max_workers=self._workers,
                mp_context=multiprocessing.get_context("spawn"),
                max_tasks_per_child=20,  # releases what decoding accumulates
            )
        return self._pool

    def _discard_pool(self) -> None:
        pool, self._pool = self._pool, None
        if pool is None:
            return
        for process in list(getattr(pool, "_processes", {}).values()):
            process.terminate()  # an overrunning preparation must not keep a CPU
        pool.shutdown(wait=False, cancel_futures=True)

    async def _prepare[T](self, function: Callable[..., T], *args: object) -> T:
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(self._executor(), function, *args)
        try:
            return await asyncio.wait_for(future, self._prepare_timeout)
        except TimeoutError:
            self._discard_pool()
            raise OcrError("timeout") from None
        except BrokenExecutor:
            self._discard_pool()
            raise OcrError("unreadable") from None

    async def _read(self, pngs: list[bytes]) -> tuple[OcrPage, ...]:
        pages: list[OcrPage] = []
        for png in pngs:
            hocr = await self._run(
                ["stdin", "stdout", "-l", LANGUAGE, "hocr"], png, limit=self._page_timeout
            )
            pages.extend(parse_hocr(hocr.decode("utf-8", "replace")))
        return tuple(pages)

    async def _run(self, arguments: list[str], stdin: bytes | None, *, limit: float) -> bytes:
        return await asyncio.to_thread(self._run_blocking, arguments, stdin, limit)

    def _run_blocking(self, arguments: list[str], stdin: bytes | None, limit: float) -> bytes:
        # One thread per process: the pages are read one after the other, the CPU is bounded.
        # A thread and `subprocess.run` (not an asyncio subprocess): it works on every event loop,
        # and the child is killed when the delay runs out.
        env = {key: os.environ[key] for key in ("PATH", "TESSDATA_PREFIX") if key in os.environ}
        env["OMP_THREAD_LIMIT"] = "1"
        try:
            done = subprocess.run(  # noqa: S603 - fixed binary, arguments we build, no shell
                [self._binary, *arguments],
                input=stdin,
                capture_output=True,
                env=env,
                timeout=limit,
                check=False,
            )
        except FileNotFoundError:
            raise RuntimeError("tesseract is not installed") from None
        except subprocess.TimeoutExpired:
            raise OcrError("timeout") from None
        if done.returncode != 0:
            raise OcrError("unreadable")
        # `--version` and `--list-langs` write to either stream, depending on the build.
        return done.stdout if done.stdout.strip() else done.stderr
