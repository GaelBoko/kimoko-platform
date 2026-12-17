"""`PdfSplitter` with pypdf, in a pool of processes (E7.2b, ADR 0048; D1: no qpdf).

A PDF protected by a password is refused (SEC-07), whatever the password.
"""

from __future__ import annotations

from typing import Final

import pypdf

from kimoko.modules.ingestion.providers import _conversion_worker
from kimoko.modules.ingestion.providers._spawn_pool import SpawnPool

__all__ = ["PypdfSplitter"]

DEFAULT_TIMEOUT_SECONDS: Final = 300.0


class PypdfSplitter:
    def __init__(self, *, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        self._timeout = timeout_seconds
        self._pool = SpawnPool()

    @property
    def library_version(self) -> str:
        return pypdf.__version__

    async def split(
        self, pdf: bytes, *, max_pages: int, timeout_seconds: float | None = None
    ) -> tuple[bytes, ...]:
        pages = await self._pool.run(
            _conversion_worker.split_pdf,
            pdf,
            max_pages,
            limit=timeout_seconds or self._timeout,
        )
        return tuple(pages)

    def close(self) -> None:
        self._pool.close()
