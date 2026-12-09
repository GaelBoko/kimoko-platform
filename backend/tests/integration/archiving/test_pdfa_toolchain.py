"""PDF/A toolchain of the `kimoko-backend` image: WeasyPrint, fonts, veraPDF (E5.2a, ADR 0029).

These tools are not installable on a developer's Windows host, so the test builds the image and
runs `pdfa_probe.py` inside it, isolated as the API is: no network, read-only root, no capability.
It is never skipped: without Docker it fails.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.docker

BACKEND = Path(__file__).resolve().parents[3]
PROBE = Path(__file__).with_name("pdfa_probe.py")
IMAGE = "kimoko-backend:pdfa-test"


def docker(*arguments: str, timeout: int) -> str:
    executable = shutil.which("docker")
    assert executable is not None, "Docker is required by this test"
    done = subprocess.run(
        [executable, *arguments],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-4000:]
    return done.stdout


@pytest.fixture(scope="module")
def observations() -> dict[str, Any]:
    docker("build", "-q", "-f", str(BACKEND / "Dockerfile"), "-t", IMAGE, str(BACKEND),
           timeout=900)  # fmt: skip
    output = docker(
        "run", "--rm", "--network", "none", "--read-only", "--tmpfs", "/tmp",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--cpus", "2", "--memory", "1g",
        "--volume", f"{PROBE.as_posix()}:/probe/pdfa_probe.py:ro",
        "--entrypoint", "python", IMAGE, "/probe/pdfa_probe.py",
        timeout=300,
    )  # fmt: skip
    result: dict[str, Any] = json.loads(output.strip().splitlines()[-1])
    return result


def test_the_rendered_page_passes_verapdf_as_pdfa_3b(observations: dict[str, Any]) -> None:
    # Text in four scripts, an image and an attached file.
    assert observations["valid"], observations["report"]
    assert observations["noto"]


def test_the_validator_refuses_what_is_not_pdfa(observations: dict[str, Any]) -> None:
    assert observations["plain_pdf_valid"] is False


def test_a_character_without_font_is_refused(observations: dict[str, Any]) -> None:
    assert observations["missing_glyph_valid"] is False


def test_rendering_reaches_neither_the_network_nor_the_files_of_the_host(
    observations: dict[str, Any],
) -> None:
    assert observations["refused"] == ["file", "http"]
