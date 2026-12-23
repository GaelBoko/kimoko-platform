"""`DerivativeMaker` with Pillow and pypdfium2 (E6.3a, ADR 0043).

Decoding and rendering run in a pool of `spawn`ed processes (`_derivative_worker`), bounded in time
and killed if they overrun, the same scheme as the OCR (ADR 0041). The container of `worker-ingest`
has no outbound network (CLAUDE.md §10.3); nothing here needs one.
"""

from __future__ import annotations

import asyncio
import multiprocessing
from collections.abc import Callable
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor
from importlib import metadata
from typing import Final

from kimoko.modules.ingestion.domain.derivatives import (
    Derivative,
    DerivativeError,
    DerivativeKind,
)
from kimoko.modules.ingestion.providers import _derivative_worker

__all__ = ["WebpDerivatives"]

DEFAULT_TIMEOUT_SECONDS: Final = 120.0


class WebpDerivatives:
    def __init__(
        self, *, workers: int = 1, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    ) -> None:
        self._workers = workers
        self._timeout = timeout_seconds
        self._pool: ProcessPoolExecutor | None = None

    async def library_versions(self) -> tuple[str, str]:
        try:
            return metadata.version("pillow"), metadata.version("pypdfium2")
        except metadata.PackageNotFoundError:
            raise RuntimeError("pillow or pypdfium2 is not installed") from None

    async def from_image(
        self, image: bytes, *, max_pixels: int, always_light: bool = False
    ) -> tuple[Derivative, ...]:
        return await self._make(
            _derivative_worker.image_derivatives, image, max_pixels, always_light
        )

    async def from_pdf(self, pdf: bytes, *, max_pixels: int) -> tuple[Derivative, ...]:
        return await self._make(_derivative_worker.pdf_thumbnail, pdf, max_pixels)

    def close(self) -> None:
        self._discard_pool()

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
            process.terminate()  # an overrunning job must not keep a CPU
        pool.shutdown(wait=False, cancel_futures=True)

    async def _make(
        self,
        function: Callable[..., list[tuple[str, bytes, int, int]]],
        data: bytes,
        *args: object,
    ) -> tuple[Derivative, ...]:
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(self._executor(), function, data, *args)
        try:
            made = await asyncio.wait_for(future, self._timeout)
        except TimeoutError:
            self._discard_pool()
            raise DerivativeError("timeout") from None
        except BrokenExecutor:
            self._discard_pool()
            raise DerivativeError("unreadable") from None
        return tuple(Derivative(DerivativeKind(k), blob, w, h) for k, blob, w, h in made)
