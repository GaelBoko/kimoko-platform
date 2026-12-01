"""A fake committed secret is detected by gitleaks with the repository configuration (SEC-14).

The fake token is assembled at runtime so that this file itself never contains a secret.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
GITLEAKS_IMAGE = (
    "zricethezav/gitleaks:v8.21.2"
    "@sha256:0e99e8821643ea5b235718642b93bb32486af9c8162c8b8731f7cbdc951a7f46"
)
DOCKER = shutil.which("docker")

pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(DOCKER is None, reason="Docker is required"),
]


def _scan(directory: Path) -> subprocess.CompletedProcess[str]:
    assert DOCKER is not None
    config = REPO_ROOT / ".gitleaks.toml"
    return subprocess.run(
        [
            DOCKER,
            "run",
            "--rm",
            "--network=none",
            "--mount",
            f"type=bind,src={directory},dst=/scan,readonly",
            "--mount",
            f"type=bind,src={config},dst=/config/gitleaks.toml,readonly",
            GITLEAKS_IMAGE,
            "dir",
            "/scan",
            "--config",
            "/config/gitleaks.toml",
            "--no-banner",
            "--redact",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )


def test_fake_secret_is_detected(tmp_path: Path) -> None:
    fake_token = "ghp_" + "Zq8wM4tR7yU2iO5pA1sD9fG3hJ6kL0xC4vB7"
    (tmp_path / "settings.py").write_text(f'GITHUB_TOKEN = "{fake_token}"\n', encoding="utf-8")
    result = _scan(tmp_path)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "leaks found" in (result.stdout + result.stderr).lower()


def test_clean_directory_passes(tmp_path: Path) -> None:
    (tmp_path / "settings.py").write_text('NAME = "kimoko"\n', encoding="utf-8")
    result = _scan(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
