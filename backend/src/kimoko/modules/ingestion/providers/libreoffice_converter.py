"""`OfficeConverter` with LibreOffice headless (E7.2b, ADR 0048; SECURITY_MODEL §12.4).

Each conversion runs in a temporary directory of its own, erased at the end:
- `HOME` and `XDG_CACHE_HOME` point into it (the image's file system is read-only and `HOME` is
  `/nonexistent`);
- LibreOffice starts on a COPY of the hardened profile (`-env:UserInstallation`), so that two
  conversions never share state and the original profile stays read-only;
- the file is copied under a name we choose, with the extension of its verified type;
- the process only receives a minimal environment (no secret of the worker) and its whole process
  group is killed when the time runs out: `soffice` is a launcher that starts `soffice.bin`.

The container of `worker-ingest` has no outbound network (CLAUDE.md §10.3); nothing here needs one.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from kimoko.modules.ingestion.domain.conversion import ConversionError, office_extension

__all__ = ["LibreOfficeConverter"]

DEFAULT_PROFILE: Final = Path("/opt/kimoko/libreoffice-profile")
_VERSION: Final = re.compile(r"LibreOffice\s+(\d+(?:\.\d+)+)")
_VERSION_TIMEOUT: Final = 120.0  # the first start of a fresh profile is slow
_MAX_PDF_BYTES: Final = 2 * 1024**3


class LibreOfficeConverter:
    def __init__(
        self,
        *,
        command: Sequence[str] = ("soffice",),
        profile: Path = DEFAULT_PROFILE,
    ) -> None:
        self._command = tuple(command)
        self._profile = profile
        self._version: str | None = None

    async def version(self) -> str:
        if self._version is None:
            output = await asyncio.to_thread(self._probe_version)
            found = _VERSION.search(output)
            if found is None:
                raise RuntimeError("libreoffice is not usable: its version cannot be read")
            self._version = found[1]
        return self._version

    async def to_pdf(self, data: bytes, media_type: str, *, timeout_seconds: float) -> bytes:
        extension = office_extension(media_type)
        return await asyncio.to_thread(self._convert, data, extension, timeout_seconds)

    # --- Blocking part: one thread, one process group ------------------------------------------

    def _environment(self, home: Path) -> dict[str, str]:
        env = {"HOME": str(home), "XDG_CACHE_HOME": str(home), "LANG": "C.UTF-8"}
        if "PATH" in os.environ:
            env["PATH"] = os.environ["PATH"]
        return env

    def _arguments(self, home: Path) -> list[str]:
        profile = home / "profile"
        shutil.copytree(self._profile, profile)
        return [
            *self._command,
            "--headless",
            "--norestore",
            "--nolockcheck",
            f"-env:UserInstallation={profile.as_uri()}",
        ]

    def _probe_version(self) -> str:
        with tempfile.TemporaryDirectory(prefix="kimoko-lo-") as name:
            home = Path(name)
            try:
                arguments = [*self._arguments(home), "--version"]
                done = self._run(arguments, home, _VERSION_TIMEOUT)
            except FileNotFoundError:
                raise RuntimeError("libreoffice is not installed") from None
            except (ConversionError, OSError):
                raise RuntimeError("libreoffice is not usable: it does not answer") from None
            return done.decode("utf-8", "replace")

    def _convert(self, data: bytes, extension: str, timeout: float) -> bytes:
        with tempfile.TemporaryDirectory(prefix="kimoko-lo-") as name:
            home = Path(name)
            source = home / f"input.{extension}"
            source.write_bytes(data)
            output = home / "out"
            output.mkdir()
            try:
                arguments = [
                    *self._arguments(home),
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(output),
                    str(source),
                ]
                self._run(arguments, home, timeout)
            except FileNotFoundError:
                raise RuntimeError("libreoffice is not installed") from None
            result = output / "input.pdf"
            if not result.is_file() or result.stat().st_size == 0:
                raise ConversionError("conversion_failed")
            if result.stat().st_size > _MAX_PDF_BYTES:
                raise ConversionError("too_large")
            pdf = result.read_bytes()
            if not pdf.startswith(b"%PDF"):
                raise ConversionError("conversion_failed")
            return pdf

    def _run(self, arguments: list[str], home: Path, timeout: float) -> bytes:
        # `subprocess` in a thread, not an asyncio subprocess: it works on every event loop.
        posix = sys.platform != "win32"
        process = subprocess.Popen(  # noqa: S603 - fixed command, arguments we build, no shell
            arguments,
            cwd=home,
            env=self._environment(home),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=posix,
        )
        try:
            output, _ = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._kill(process)
            raise ConversionError("timeout") from None
        finally:
            self._kill(process)  # whatever is left of the group (`soffice.bin`)
        if process.returncode != 0:
            raise ConversionError("conversion_failed")
        return output

    @staticmethod
    def _kill(process: subprocess.Popen[bytes]) -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            if sys.platform == "win32":
                process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
        with contextlib.suppress(subprocess.TimeoutExpired, ValueError):
            process.communicate(timeout=5)
