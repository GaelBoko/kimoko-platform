"""Port of the antivirus (E3.4; SECURITY_MODEL §12.1). Pure: the adapter speaks to clamd."""

from __future__ import annotations

from collections.abc import AsyncIterable
from dataclasses import dataclass
from typing import Protocol

__all__ = ["ScanResult", "ScannerError", "VirusScanner"]


class ScannerError(Exception):
    """The scan did not complete (clamd down, size limit, protocol error). Never a success
    (INV-11): the job fails and runs again."""


@dataclass(frozen=True, slots=True)
class ScanResult:
    infected: bool
    signature: str | None = None


class VirusScanner(Protocol):
    async def scan(self, chunks: AsyncIterable[bytes]) -> ScanResult: ...
