"""`PdfaValidator` with veraPDF (ADR 0029).

The JVM options and the class path are those used to build the class data archive in the image
(`backend/Dockerfile`): with other options the archive is silently ignored and every validation
takes twice as long. Only a `PASS` is a success (INV-11): a validator that crashed, timed out or
printed something unexpected reports `error`, never `passed`.
"""

from __future__ import annotations

import asyncio
import contextlib
import tempfile
from pathlib import Path
from typing import Final

from kimoko.modules.archiving.domain.rendition import ValidationReport

__all__ = ["VeraPdfValidator"]

FLAVOUR: Final = "3b"
DEFAULT_TIMEOUT_SECONDS: Final = 30.0


class VeraPdfValidator:
    def __init__(
        self,
        *,
        concurrency: int = 2,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        java: str = "java",
        class_path: str = "/opt/verapdf/bin/*",
        class_archive: str = "/opt/verapdf/verapdf.jsa",
    ) -> None:
        self._slots = asyncio.Semaphore(concurrency)
        self._timeout = timeout_seconds
        self._command = (
            java,
            "-XX:+UseSerialGC",
            "-XX:TieredStopAtLevel=1",
            "-XX:-UsePerfData",
            "-Xmx256m",
            f"-XX:SharedArchiveFile={class_archive}",
            "-Dfile.encoding=UTF8",
            "-cp",
            class_path,
            "org.verapdf.apps.GreenfieldCliWrapper",
            "--flavour",
            FLAVOUR,
            "--format",
            "text",
        )

    async def validate(self, pdf: bytes) -> ValidationReport:
        async with self._slots:
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder, "page.pdf")
                await asyncio.to_thread(path.write_bytes, pdf)
                return await self._run(path)

    async def _run(self, path: Path) -> ValidationReport:
        try:
            process = await asyncio.create_subprocess_exec(
                *self._command,
                str(path),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError:
            return ValidationReport("error", FLAVOUR, "validator_unavailable")
        try:
            output, _ = await asyncio.wait_for(process.communicate(), self._timeout)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
            return ValidationReport("error", FLAVOUR, "timeout")
        verdict = output.decode("utf-8", "replace").split(maxsplit=1)
        if verdict and verdict[0] == "PASS":
            return ValidationReport("passed", FLAVOUR)
        if verdict and verdict[0] == "FAIL":
            return ValidationReport("failed", FLAVOUR)
        return ValidationReport("error", FLAVOUR, "unexpected_output")
