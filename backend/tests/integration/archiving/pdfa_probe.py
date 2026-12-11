"""Runs INSIDE the `kimoko-backend` image (test_pdfa_toolchain.py), not on the host.

Renders a PDF/A-3b page carrying what an archived page will carry (text in several scripts, an
image, an attached file), validates it with veraPDF, and prints one JSON line of observations.
"""

from __future__ import annotations

import base64
import hashlib
import json
import resource
import subprocess
import sys
import time
from typing import Any

from weasyprint import HTML, Attachment
from weasyprint.urls import URLFetcher

VERAPDF = (
    "java",
    "-XX:+UseSerialGC",
    "-XX:TieredStopAtLevel=1",
    "-XX:-UsePerfData",
    "-Xmx256m",
    "-XX:SharedArchiveFile=/opt/verapdf/verapdf.jsa",
    "-Dfile.encoding=UTF8",
    "-cp",
    "/opt/verapdf/bin/*",
    "org.verapdf.apps.GreenfieldCliWrapper",
)
# A 1x1 PNG.
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
TEXTS = {
    "fr": "Le marché de 1958, « à l'œuvre » — Évêché de Mouyondzi.",
    "ln": "Mbɔ́tɛ, ndɛngɛ nini? Bɔ́ngɔ́ mpɛ́.",
    "ru": "Память и источники.",
    "ar": "الذاكرة والمصادر",
}


def page() -> str:
    paragraphs = "".join(f'<p lang="{lang}">{text}</p>' for lang, text in TEXTS.items())
    image = base64.b64encode(PIXEL).decode()
    return (
        '<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Sonde</title>'
        "<style>@page { size: A4; margin: 2cm } body { font-family: 'Noto Serif', serif }"
        # PDF/A forbids image interpolation, which WeasyPrint requests unless told otherwise.
        " img { width: 4cm; height: 4cm; image-rendering: crisp-edges }</style></head><body>"
        f'{paragraphs}<img alt="pixel" src="data:image/png;base64,{image}">'
        '<img alt="outside" src="http://example.invalid/leak.png">'
        '<img alt="host file" src="file:///etc/hostname">'
        "</body></html>"
    )


class RefusingFetcher(URLFetcher):  # type: ignore[misc]  # WeasyPrint ships no type stubs
    """Only inline data: no network, no file of the host (SECURITY_MODEL: WeasyPrint)."""

    def __init__(self) -> None:
        super().__init__(allowed_protocols=("data",))
        self.refused: list[str] = []

    def fetch(self, url: str, headers: Any = None) -> Any:
        if not url.startswith("data:"):
            self.refused.append(url.split(":", 1)[0])
            raise ValueError("resource refused")
        return super().fetch(url, headers)


def render() -> tuple[bytes, list[str]]:
    fetcher = RefusingFetcher()
    attachment = Attachment(
        string=b"%PDF-1.4 original kept as is",
        name="original.pdf",
        description="Fichier d'origine",
        relationship="Source",
        url_fetcher=fetcher,
    )
    document = HTML(string=page(), url_fetcher=fetcher)
    pdf = document.write_pdf(pdf_variant="pdf/a-3b", attachments=[attachment])
    assert pdf is not None
    return pdf, fetcher.refused


def validate(path: str) -> tuple[bool, str]:
    done = subprocess.run(
        [*VERAPDF, "--flavour", "3b", "--format", "text", path],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return done.stdout.startswith("PASS"), (done.stdout + done.stderr)[:2000]


def main() -> None:
    started = time.monotonic()
    pdf, refused = render()
    first_render = time.monotonic() - started
    started = time.monotonic()
    again, _ = render()
    second_render = time.monotonic() - started

    with open("/tmp/page.pdf", "wb") as handle:
        handle.write(pdf)
    started = time.monotonic()
    valid, report = validate("/tmp/page.pdf")
    validation = time.monotonic() - started

    # The validator must be able to refuse: a plain PDF is not PDF/A.
    plain = HTML(string="<p>plain</p>").write_pdf()
    assert plain is not None
    with open("/tmp/plain.pdf", "wb") as handle:
        handle.write(plain)
    plain_valid, _ = validate("/tmp/plain.pdf")

    # A character no embedded font has (no CJK font, ADR 0029) must never be sealed as a blank box.
    missing = HTML(string='<html lang="zh"><title>x</title><p>记忆</p>').write_pdf(
        pdf_variant="pdf/a-3b"
    )
    assert missing is not None
    with open("/tmp/missing.pdf", "wb") as handle:
        handle.write(missing)
    missing_glyph_valid, _ = validate("/tmp/missing.pdf")

    fonts = subprocess.run(
        ["fc-list", ":", "family"], capture_output=True, text=True, check=False
    ).stdout
    json.dump(
        {
            "valid": valid,
            "report": report,
            "plain_pdf_valid": plain_valid,
            "missing_glyph_valid": missing_glyph_valid,
            "refused": sorted(refused),
            "size": len(pdf),
            "sha256": hashlib.sha256(pdf).hexdigest(),
            "same_bytes_twice": pdf == again,
            "noto": "Noto Serif" in fonts,
            # `resource` is POSIX only: this probe runs in the Linux image, never on Windows.
            "child_peak_mib": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss  # type: ignore[attr-defined,unused-ignore]
            // 1024,
            "seconds": {
                "first_render": round(first_render, 2),
                "second_render": round(second_render, 2),
                "validation": round(validation, 2),
            },
        },
        sys.stdout,
    )


if __name__ == "__main__":
    main()
