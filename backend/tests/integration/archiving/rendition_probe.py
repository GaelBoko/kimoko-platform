"""Runs INSIDE the `kimoko-backend` image (test_rendition.py), not on the host.

Drives the real `WeasyPrintRenderer` and `VeraPdfValidator` of module `archiving` on pages that
carry every kind of block, and prints one JSON object of observations.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import time
from datetime import date
from io import BytesIO

from PIL import Image

from kimoko.modules.archiving.domain.rendition import (
    PageLabels,
    RenditionBlock,
    RenditionError,
    RenditionFile,
    RenditionPage,
)
from kimoko.modules.archiving.providers.verapdf_validator import VeraPdfValidator
from kimoko.modules.archiving.providers.weasyprint_renderer import WeasyPrintRenderer
from kimoko.modules.publication.domain.inspection import inspect

LABELS = PageLabels(
    undated="Non datée",
    pdf_attached="Fichier PDF joint à cette page",
    audio_file="Fichier audio",
    sha256="Empreinte SHA-256",
    media_type="Type de fichier",
    size="Taille en octets",
)
TEXTS = [
    "Le marché de 1958, « à l'œuvre » — Évêché de Mouyondzi.",
    "Mbɔ́tɛ, ndɛngɛ nini? Bɔ́ngɔ́ mpɛ́.",
    "Память и источники.",
    "الذاكرة والمصادر",
]


def encode(image: Image.Image, fmt: str, **options: object) -> bytes:
    out = BytesIO()
    image.save(out, fmt, **options)
    return out.getvalue()


def file(media_type: str, content: bytes) -> RenditionFile:
    return RenditionFile(media_type, hashlib.sha256(content).hexdigest(), len(content), content)


def text(position: int, *paragraphs: str, language: str = "fr") -> RenditionBlock:
    document = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": value}]}
            for value in paragraphs
        ],
    }
    return RenditionBlock(position, "text", language, text_content=document)


def page(*blocks: RenditionBlock) -> RenditionPage:
    return RenditionPage(
        title="Le marché de 1958",
        language="fr",
        date_start=date(1958, 3, 12),
        date_end=None,
        date_precision="day",
        author_label="Collecte communautaire",
        section_label=None,
        blocks=blocks,
    )


def pixels(mode: str, size: tuple[int, int] = (40, 30)) -> Image.Image:
    return Image.new(mode, size, "white" if mode != "CMYK" else (0, 0, 0, 0))


async def code_of(renderer: WeasyPrintRenderer, subject: RenditionPage) -> str:
    try:
        await renderer.render(subject, LABELS)
    except RenditionError as error:
        return error.code
    return "rendered"


async def main() -> None:
    renderer = WeasyPrintRenderer(workers=2, timeout_seconds=20)
    validator = VeraPdfValidator()
    observed: dict[str, object] = {}

    # Every kind of block, every image format a person can upload.
    pdf_original = b"%PDF-1.4\n% an original kept as it was uploaded\n"
    blocks = [
        text(1, *TEXTS),
        RenditionBlock(
            2, "image", "fr", "PNG", file=file("image/png", encode(pixels("RGBA"), "PNG"))
        ),
        RenditionBlock(
            3, "image", "fr", "JPEG", file=file("image/jpeg", encode(pixels("RGB"), "JPEG"))
        ),
        RenditionBlock(
            4, "image", "fr", "TIFF", file=file("image/tiff", encode(pixels("RGB"), "TIFF"))
        ),
        RenditionBlock(
            5, "image", "fr", "CMYK", file=file("image/jpeg", encode(pixels("CMYK"), "JPEG"))
        ),
        RenditionBlock(6, "image", "fr", "GIF", file=file("image/gif", encode(pixels("P"), "GIF"))),
        RenditionBlock(
            7, "image", "fr", "16 bits", file=file("image/png", encode(pixels("I;16"), "PNG"))
        ),
        RenditionBlock(8, "pdf", "fr", "Rapport", file=file("application/pdf", pdf_original)),
        RenditionBlock(9, "audio", "fr", "Entretien", file=file("audio/flac", b"fLaC" + b"0" * 64)),
    ]
    started = time.monotonic()
    pdf = await renderer.render(page(*blocks), LABELS)
    observed["render_seconds"] = round(time.monotonic() - started, 2)
    started = time.monotonic()
    report = await validator.validate(pdf)
    observed["validate_seconds"] = round(time.monotonic() - started, 2)
    observed["full_page"] = {
        "outcome": report.outcome,
        "detail": report.detail,
        "size": len(pdf),
        "is_pdf": pdf.startswith(b"%PDF-"),
        "has_attachment": b"/EmbeddedFile" in pdf,
        "pdf_original_stored_as_is": pdf_original in pdf or b"EmbeddedFile" in pdf,
        "mentions_brand": b"kimoko" in pdf.lower(),
    }

    # What the checks of a publication read in that PDF/A (E10.3c2, ADR 0063).
    plain = await renderer.render(page(*blocks[:2]), LABELS)
    for name, content in (("inspection_full", pdf), ("inspection_plain", plain)):
        found = inspect(content)
        observed[name] = {
            "media_type": found.media_type,
            "readable": found.readable,
            "active_content": list(found.active_content),
            "hidden_metadata": dict(found.hidden_metadata),
        }

    # Once warmed up (done when the API starts), even the first preview is quick.
    fresh = WeasyPrintRenderer(workers=2, timeout_seconds=20)
    await fresh.warm_up()
    started = time.monotonic()
    await fresh.render(page(text(1, *TEXTS), blocks[1]), LABELS)
    observed["first_render_after_warm_up_seconds"] = round(time.monotonic() - started, 2)
    fresh.close()

    # A typical page (text in four scripts and one image), after the pool and the fonts are warm.
    typical = page(text(1, *TEXTS), blocks[1])
    await renderer.render(typical, LABELS)
    started = time.monotonic()
    typical_pdf = await renderer.render(typical, LABELS)
    observed["typical_render_seconds"] = round(time.monotonic() - started, 2)
    started = time.monotonic()
    observed["typical_outcome"] = (await validator.validate(typical_pdf)).outcome
    observed["typical_validate_seconds"] = round(time.monotonic() - started, 2)

    # A character no embedded font has is never sealed as a blank box.
    no_font = await renderer.render(page(text(1, "记忆")), LABELS)
    observed["missing_glyph"] = (await validator.validate(no_font)).outcome

    # The validator never says `passed` for what it cannot decide (INV-11).
    observed["not_a_pdf"] = (await validator.validate(b"not a pdf at all")).outcome
    observed["empty"] = (await validator.validate(b"")).outcome
    observed["no_java"] = (await VeraPdfValidator(java="/nonexistent/java").validate(pdf)).outcome
    slow = await VeraPdfValidator(timeout_seconds=0.05).validate(pdf)
    observed["validator_timeout"] = [slow.outcome, slow.detail]

    # Images that cannot or must not be rendered.
    broken = RenditionBlock(1, "image", "fr", file=file("image/png", b"\x89PNG not an image"))
    huge = RenditionBlock(
        1, "image", "fr", file=file("image/png", encode(pixels("1", (8000, 8000)), "PNG"))
    )
    observed["broken_image"] = await code_of(renderer, page(broken))
    observed["huge_image"] = await code_of(renderer, page(huge))

    # A render that overruns is killed, and the pool serves the next one.
    impatient = WeasyPrintRenderer(workers=1, timeout_seconds=0.01)
    observed["render_timeout"] = await code_of(impatient, page(*blocks))
    impatient._timeout = 20.0
    observed["after_timeout"] = await code_of(impatient, page(text(1, "Bonjour")))
    impatient.close()
    renderer.close()
    json.dump(observed, sys.stdout)


if __name__ == "__main__":
    asyncio.run(main())
