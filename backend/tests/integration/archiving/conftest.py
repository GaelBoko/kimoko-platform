"""The tools of the PDF/A representation only exist in the image (ADR 0029): build it once."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

BACKEND = Path(__file__).resolve().parents[3]
HERE = Path(__file__).parent
IMAGE = "kimoko-backend:archiving-test"


def docker(*arguments: str, timeout: int) -> str:
    executable = shutil.which("docker")
    assert executable is not None, "Docker is required by these tests (never skipped)"
    done = subprocess.run(
        [executable, *arguments],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    assert done.returncode == 0, (done.stderr or done.stdout)[-4000:]
    return done.stdout


@pytest.fixture(scope="session")
def probe() -> Callable[[str], dict[str, Any]]:
    """Run a script of this folder in the image, isolated as the API is: no network, read-only
    root, no capability, the CPU and memory limits of Compose."""
    docker("build", "-q", "-f", str(BACKEND / "Dockerfile"), "-t", IMAGE, str(BACKEND),
           timeout=900)  # fmt: skip

    def run(script: str) -> dict[str, Any]:
        output = docker(
            "run", "--rm", "--network", "none", "--read-only", "--tmpfs", "/tmp",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--cpus", "2", "--memory", "1g",
            "--volume", f"{(HERE / script).as_posix()}:/probe/{script}:ro",
            "--entrypoint", "python", IMAGE, f"/probe/{script}",
            timeout=600,
        )  # fmt: skip
        result: dict[str, Any] = json.loads(output.strip().splitlines()[-1])
        return result

    return run


from tests.fixtures.archive_api import archive_env, client, people  # noqa: E402, F401 - fixtures
