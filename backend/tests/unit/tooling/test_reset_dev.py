"""`make reset-dev` refuses to run outside the dev environment (DEP-19)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
SCRIPT = REPO_ROOT / "infra" / "compose" / "scripts" / "reset-dev.sh"
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(BASH is None, reason="bash is required")


def _run(
    tmp_path: Path, env_file: str | None, environment: str | None
) -> subprocess.CompletedProcess[str]:
    """Run a copy of the script with --check in an isolated compose directory."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(SCRIPT, scripts / SCRIPT.name)
    if env_file is not None:
        (tmp_path / ".env").write_text(env_file, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "KIMOKO_ENVIRONMENT"}
    if environment is not None:
        env["KIMOKO_ENVIRONMENT"] = environment
    assert BASH is not None
    return subprocess.run(
        [BASH, (scripts / SCRIPT.name).as_posix(), "--check"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("environment", ["prod", "staging", "test", "", "DEV"])
def test_refused_when_variable_is_not_dev(tmp_path: Path, environment: str) -> None:
    result = _run(tmp_path, env_file="KIMOKO_ENVIRONMENT=dev\n", environment=environment or None)
    if environment == "":
        # empty variable: falls back to the .env file, which says dev
        assert result.returncode == 0
    else:
        assert result.returncode == 1
        assert "DEP-19" in result.stderr


def test_variable_wins_over_env_file(tmp_path: Path) -> None:
    result = _run(tmp_path, env_file="KIMOKO_ENVIRONMENT=dev\n", environment="prod")
    assert result.returncode == 1


def test_refused_without_any_environment(tmp_path: Path) -> None:
    result = _run(tmp_path, env_file=None, environment=None)
    assert result.returncode == 1


def test_refused_when_env_file_says_prod(tmp_path: Path) -> None:
    result = _run(tmp_path, env_file="KIMOKO_ENVIRONMENT=prod\r\n", environment=None)
    assert result.returncode == 1


def test_accepted_in_dev(tmp_path: Path) -> None:
    result = _run(tmp_path, env_file="KIMOKO_ENVIRONMENT=dev\n", environment="dev")
    assert result.returncode == 0, result.stderr
