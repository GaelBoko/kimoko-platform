"""Words printed on the archivable representation, from the message catalogues (H-16)."""

from __future__ import annotations

from kimoko.core import i18n
from kimoko.modules.archiving.domain.rendition import PageLabels

__all__ = ["page_labels"]


def page_labels(locale: str) -> PageLabels:
    def word(name: str) -> str:
        return i18n.translate(f"archiving.rendition.{name}", locale)

    return PageLabels(
        undated=word("undated"),
        pdf_attached=word("pdf_attached"),
        audio_file=word("audio_file"),
        sha256=word("sha256"),
        media_type=word("media_type"),
        size=word("size"),
    )
