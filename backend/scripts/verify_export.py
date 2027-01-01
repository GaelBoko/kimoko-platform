#!/usr/bin/env python3
"""Verify a Kimoko document export outside the platform (BagIt 1.0, RFC 8493; ADR 0093).

Usage: python3 verify_export.py <export.zip | extracted folder>
Exit code 0: the package is complete and intact; 1: a problem is listed; 2: unreadable.

Python 3.9+ standard library only, no dependency on the platform. Checked:
1. `bagit.txt`, then every file of `manifest-sha256.txt` (payload) and of `tagmanifest-sha256.txt`
   (tag files) by SHA-256, with no file missing nor unlisted, and `Payload-Oxum`;
2. for each archived page of `index.json`: the SHA-256 of its `manifest.json` is its `sealed_hash`,
   and every digest the sealed manifest names (rendition, block files and texts, consent proofs)
   is a payload file of the page;
3. a withdrawn page has no file at all: only its tombstone in the index.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import IO, Any

_CHUNK = 1 << 20


class _Bag:
    def __init__(self, path: Path) -> None:
        self._zip: zipfile.ZipFile | None = None
        self._dir = path
        self._root = ""
        if path.is_dir():
            names = [
                Path(base, f).relative_to(path).as_posix()
                for base, _, files in os.walk(path)
                for f in files
            ]
        else:
            self._zip = zipfile.ZipFile(path)
            names = [n for n in self._zip.namelist() if not n.endswith("/")]
            tops = (n[: -len("bagit.txt")] for n in names if n.split("/")[-1] == "bagit.txt")
            roots = sorted(tops, key=len)
            self._root = roots[0] if roots else ""
        self.names = {n[len(self._root) :] for n in names if n.startswith(self._root)}

    def open(self, name: str) -> IO[bytes]:
        if self._zip is not None:
            return self._zip.open(self._root + name)
        return (self._dir / name).open("rb")

    def read(self, name: str) -> bytes:
        with self.open(name) as handle:
            return handle.read()

    def sha256(self, name: str) -> tuple[str, int]:
        digest, size = hashlib.sha256(), 0
        with self.open(name) as handle:
            while chunk := handle.read(_CHUNK):
                digest.update(chunk)
                size += len(chunk)
        return digest.hexdigest(), size


def _safe(name: str) -> bool:
    return (
        bool(name) and not name.startswith("/") and ".." not in name.split("/") and "\\" not in name
    )


def _manifest(bag: _Bag, name: str, problems: list[str]) -> dict[str, str]:
    entries: dict[str, str] = {}
    for line in bag.read(name).decode("utf-8", "replace").splitlines():
        digest, _, path = line.partition("  ")
        if len(digest) != 64 or not _safe(path) or path in entries:
            problems.append(f"{name}: malformed line {line!r}")
        else:
            entries[path] = digest.lower()
    return entries


def _check_files(
    bag: _Bag, name: str, expected: set[str], problems: list[str]
) -> tuple[dict[str, str], int]:
    entries, total = _manifest(bag, name, problems), 0
    for path in sorted(expected - set(entries)):
        problems.append(f"{name}: {path} is not listed")
    for path, digest in sorted(entries.items()):
        if path not in bag.names:
            problems.append(f"{name}: {path} is missing")
            continue
        actual, size = bag.sha256(path)
        total += size
        if actual != digest:
            problems.append(f"{path}: SHA-256 {actual} instead of {digest}")
    return entries, total


def _sealed_digests(manifest: dict[str, Any]) -> Iterator[str]:  # Any: JSON of the package
    yield str(manifest["archival_rendition"]["sha256"])
    for block in manifest["blocks"]:
        file = block.get("file")
        yield str(file["sha256"] if file else block["content_sha256"])
    for consent in manifest["consents"]:
        if consent.get("proof_sha256") is not None:
            yield str(consent["proof_sha256"])


def _check_pages(bag: _Bag, payload: dict[str, str], problems: list[str]) -> None:
    index = json.loads(bag.read("index.json"))
    for page in index["pages"]:
        number, folder = page["number"], f"data/pages/{page['number']:04d}/"
        files = {p: d for p, d in payload.items() if p.startswith(folder)}
        if page["state"] != "archived":
            if files:
                problems.append(f"page {number}: withdrawn, yet {len(files)} file(s) exported")
            continue
        manifest_path = folder + "manifest.json"
        if files.get(manifest_path) != page["sealed_hash"]:
            problems.append(f"page {number}: manifest.json does not match sealed_hash")
            continue
        manifest = json.loads(bag.read(manifest_path))
        if manifest["page"]["number"] != number:
            problems.append(f"page {number}: the sealed manifest names another page")
        for digest in _sealed_digests(manifest):
            if digest not in files.values():
                problems.append(f"page {number}: sealed content {digest} is not in the export")


def verify(path: Path) -> list[str]:
    """Every problem found; an empty list means the export is complete and intact."""
    bag, problems = _Bag(path), []
    if not all(_safe(n) for n in bag.names):
        return ["unsafe file name in the package"]
    if "BagIt-Version: 1.0" not in bag.read("bagit.txt").decode("utf-8", "replace").splitlines():
        problems.append("bagit.txt: not a BagIt 1.0 package")
    data = {n for n in bag.names if n.startswith("data/")}
    payload, total = _check_files(bag, "manifest-sha256.txt", data, problems)
    tags = bag.names - data - {"tagmanifest-sha256.txt"}
    _check_files(bag, "tagmanifest-sha256.txt", tags, problems)
    info = dict(
        line.split(": ", 1)
        for line in bag.read("bag-info.txt").decode("utf-8", "replace").splitlines()
        if ": " in line
    )
    if info.get("Payload-Oxum") != f"{total}.{len(payload)}":
        problems.append("bag-info.txt: Payload-Oxum does not match the payload")
    try:
        _check_pages(bag, payload, problems)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        problems.append(f"index.json or a sealed manifest is unreadable: {exc!r}")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[2])  # the usage line
        return 2
    try:
        problems = verify(Path(argv[1]))
    except (OSError, KeyError, ValueError, TypeError, zipfile.BadZipFile) as exc:
        print(f"UNREADABLE: {exc!r}")
        return 2
    for problem in problems:
        print(f"PROBLEM: {problem}")
    print("FAILED" if problems else "OK: the export is complete and intact")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
