"""Fail if the abandoned product name appears anywhere in the repository.

Rule: CLAUDE.md §0 and ADR 0009. The only allowed locations are CLAUDE.md and ADR 0009.
The search is case-insensitive and covers file contents and file paths of every file
tracked by git or untracked but not ignored.

The forbidden name is stored as code points so that this script does not contain it.

Usage: python backend/scripts/check_forbidden_names.py [--root PATH]
Exit code: 0 when clean, 1 when an occurrence is found.
"""

from __future__ import annotations

import argparse
import fnmatch
import subprocess
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

FORBIDDEN_NAME = "".join(chr(c) for c in (97, 114, 99, 104, 105, 112, 101, 108))
ALLOWED_PATHS = ("CLAUDE.md", "docs/adr/0009-*.md")
MAX_FILE_BYTES = 5 * 1024 * 1024


def _git_files(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        capture_output=True,
        check=True,
    )
    return sorted({p for p in result.stdout.decode("utf-8").split("\0") if p})


def _is_allowed(rel_path: str) -> bool:
    return any(fnmatch.fnmatch(rel_path, pattern) for pattern in ALLOWED_PATHS)


def find_occurrences(root: Path, files: Iterable[str]) -> list[str]:
    """Return human-readable `path:line` locations of the forbidden name."""
    needle = FORBIDDEN_NAME.lower()
    found: list[str] = []
    for rel_path in files:
        if _is_allowed(rel_path):
            continue
        if needle in rel_path.lower():
            found.append(f"{rel_path}: (nom de fichier)")
        path = root / rel_path
        if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            continue
        data = path.read_bytes()
        if b"\0" in data[:8192]:
            continue  # binary file
        text = data.decode("utf-8", errors="replace").lower()
        if needle not in text:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if needle in line:
                found.append(f"{rel_path}:{number}")
    return found


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    default_root = Path(__file__).resolve().parents[2]
    parser.add_argument("--root", type=Path, default=default_root)
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()

    occurrences = find_occurrences(root, _git_files(root))
    if occurrences:
        print("Ancien nom du produit trouvé (interdit, CLAUDE.md §0, ADR 0009) :")
        for location in occurrences:
            print(f"  {location}")
        return 1
    print("check_forbidden_names: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
