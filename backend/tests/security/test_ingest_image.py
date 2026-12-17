"""Tools and LibreOffice profile of `worker-ingest` (E7.2a; ADR 0048; SECURITY_MODEL.md §12.4).

Static checks on the files that build the image: they hold the decisions of ADR 0048 without a
Docker build (the build itself carries a conversion check, and RCT-E7-02 measures the image).
"""

from __future__ import annotations

import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
DOCKERFILE = (BACKEND / "Dockerfile.ingest").read_text(encoding="utf-8")
PROFILE = (BACKEND / "docker/libreoffice/user/registrymodifications.xcu").read_text(
    encoding="utf-8"
)
_START = DOCKERFILE.index("apt-get install")
INSTALLED = DOCKERFILE[_START : DOCKERFILE.index("rm -rf", _START)]


def test_the_install_list_is_read_whole():
    # Guards the two tests below against an empty list.
    for package in ("libmagic1", "ffmpeg", "tesseract-ocr", "fonts-noto-core"):
        assert package in INSTALLED


def test_libreoffice_is_installed_for_the_three_office_families():
    for package in ("libreoffice-writer", "libreoffice-calc", "libreoffice-impress"):
        assert package in INSTALLED


def test_the_tools_that_adr_0048_leaves_out_are_not_installed():
    # The PDF/A is made at archiving (ADR 0029) and the text is read after it (H-20); Ghostscript
    # is AGPL.
    for tool in ("ocrmypdf", "ghostscript", "qpdf", "exiftool", "mat2", "libimage-exiftool-perl"):
        assert tool not in INSTALLED.lower(), tool


def test_the_profile_runs_no_macro_and_follows_no_link():
    assert re.search(r'MacroSecurityLevel"[^>]*><value>3</value>', PROFILE)
    assert re.search(r'DisableMacrosExecution"[^>]*><value>true</value>', PROFILE)
    assert re.search(r'BlockUntrustedRefererLinks"[^>]*><value>true</value>', PROFILE)


def test_the_profile_is_copied_read_only_and_the_container_stays_non_root():
    assert "COPY --chown=root:root docker/libreoffice/" in DOCKERFILE
    assert DOCKERFILE.index("USER 10001:10001") > DOCKERFILE.index("COPY --chown=root:root docker/")


def test_the_build_converts_a_document_or_fails():
    assert "--convert-to pdf" in DOCKERFILE
    assert "%PDF" in DOCKERFILE


def test_the_profile_reaches_the_build_context():
    assert "!docker/" in (BACKEND / ".dockerignore").read_text(encoding="utf-8").splitlines()
