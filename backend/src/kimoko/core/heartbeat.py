"""Worker heartbeat file and its probe (DEP-04, DEPLOYMENT.md §5).

A worker rewrites a small file every `INTERVAL`; the container probe (`kimoko worker-healthcheck`)
fails when the instant written in it is older than `MAX_AGE`. The beat runs on the worker's event
loop, so a blocked loop stops it: a stuck worker turns `unhealthy`, a busy one does not. The file
holds an instant only (no content, no identifier); it lives on the container's tmpfs.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Final

from kimoko.core import clock

__all__ = ["DEFAULT_PATH", "INTERVAL", "MAX_AGE", "beat", "beating", "is_alive"]

DEFAULT_PATH: Final = Path("/tmp/kimoko-worker-heartbeat")  # noqa: S108 - container tmpfs
INTERVAL: Final = timedelta(seconds=5)
MAX_AGE: Final = timedelta(seconds=30)


def beat(path: Path | None = None) -> None:
    """Write the current instant, atomically (the probe never reads a half-written file)."""
    path = path or DEFAULT_PATH
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(clock.now().isoformat(), encoding="ascii")
    os.replace(temporary, path)


def is_alive(path: Path | None = None, *, max_age: timedelta = MAX_AGE) -> bool:
    """True when the file holds an instant at most `max_age` old (and not from the future)."""
    try:
        instant = datetime.fromisoformat((path or DEFAULT_PATH).read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return False
    if instant.tzinfo is None:
        return False
    age = clock.now() - instant
    return timedelta(0) - INTERVAL <= age <= max_age


async def _beat_forever(path: Path, interval: timedelta) -> None:
    while True:
        beat(path)
        await asyncio.sleep(interval.total_seconds())


@contextlib.asynccontextmanager
async def beating(
    path: Path | None = None, *, interval: timedelta = INTERVAL
) -> AsyncIterator[None]:
    """Beat once at once (the probe's `start_period` is short), then every `interval`."""
    path = path or DEFAULT_PATH
    beat(path)
    task = asyncio.create_task(_beat_forever(path, interval))
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        with contextlib.suppress(FileNotFoundError):
            path.unlink()
