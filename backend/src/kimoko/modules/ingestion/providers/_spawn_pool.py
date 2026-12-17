"""A pool of `spawn`ed processes, bounded in time, for the conversions (E7.2b, ADR 0048).

Same scheme as the text of a PDF and the derivatives (ADR 0040, 0043): untrusted input is parsed in
a process that the parent kills when it overruns. A forked process would inherit the worker's
connections and keys, hence `spawn`.
"""

from __future__ import annotations

import asyncio
import multiprocessing
from collections.abc import Callable
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor

from kimoko.modules.ingestion.domain.conversion import ConversionError

__all__ = ["SpawnPool"]


class SpawnPool:
    def __init__(self, *, workers: int = 1) -> None:
        self._workers = workers
        self._pool: ProcessPoolExecutor | None = None

    def _executor(self) -> ProcessPoolExecutor:
        if self._pool is None:
            self._pool = ProcessPoolExecutor(
                max_workers=self._workers,
                mp_context=multiprocessing.get_context("spawn"),
                max_tasks_per_child=20,  # releases what parsing accumulates
            )
        return self._pool

    def close(self) -> None:
        pool, self._pool = self._pool, None
        if pool is None:
            return
        for process in list(getattr(pool, "_processes", {}).values()):
            process.terminate()  # an overrunning conversion must not keep a CPU
        pool.shutdown(wait=False, cancel_futures=True)

    async def run[T](self, function: Callable[..., T], *args: object, limit: float) -> T:
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(self._executor(), function, *args)
        try:
            return await asyncio.wait_for(future, limit)
        except TimeoutError:
            self.close()
            raise ConversionError("timeout") from None
        except BrokenExecutor:
            self.close()
            raise ConversionError("unreadable") from None
