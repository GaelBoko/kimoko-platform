"""Forbidden product name check (CLAUDE.md §0, ADR 0009)."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for rel, body in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return tmp_path


@pytest.fixture
def name(forbidden_names: ModuleType) -> str:
    value: str = forbidden_names.FORBIDDEN_NAME
    return value


def test_repository_is_clean(forbidden_names: ModuleType) -> None:
    assert forbidden_names.main(["--root", str(REPO_ROOT)]) == 0


@pytest.mark.parametrize("variant", [str.lower, str.upper, str.capitalize])
def test_occurrence_in_content_fails(
    forbidden_names: ModuleType, name: str, tmp_path: Path, variant: Callable[[str], str]
) -> None:
    root = _repo(tmp_path, {"src/app.py": f"TITLE = '{variant(name)} platform'\n"})
    assert forbidden_names.main(["--root", str(root)]) == 1


def test_occurrence_in_file_name_fails(
    forbidden_names: ModuleType, name: str, tmp_path: Path
) -> None:
    root = _repo(tmp_path, {f"docs/{name}-notes.md": "rien\n"})
    assert forbidden_names.main(["--root", str(root)]) == 1


def test_allowed_locations(forbidden_names: ModuleType, name: str, tmp_path: Path) -> None:
    root = _repo(
        tmp_path,
        {
            "CLAUDE.md": f"ancien nom : {name}\n",
            "docs/adr/0009-nom-du-produit-kimoko.md": f"{name}\n",
            "README.md": "Kimoko\n",
        },
    )
    assert forbidden_names.main(["--root", str(root)]) == 0


def test_other_adr_is_not_allowed(forbidden_names: ModuleType, name: str, tmp_path: Path) -> None:
    root = _repo(tmp_path, {"docs/adr/0010-autre.md": f"{name}\n"})
    assert forbidden_names.main(["--root", str(root)]) == 1


def test_ignored_files_are_skipped(forbidden_names: ModuleType, name: str, tmp_path: Path) -> None:
    root = _repo(tmp_path, {".gitignore": "build/\n", "build/out.txt": f"{name}\n"})
    assert forbidden_names.main(["--root", str(root)]) == 0
