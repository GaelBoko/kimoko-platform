"""Words printed on a partial public copy (E11.2c2, ADR 0070; H-16).

The same words as the archived page (`archiving.api.page_labels`), except the heading of a PDF
block: in the public copy it is no longer attached but published apart. And the mention
« Extrait — blocs publiés » of a partial copy.
"""

from __future__ import annotations

from dataclasses import replace

from kimoko.core import i18n
from kimoko.modules.archiving.api import PageLabels, page_labels

__all__ = ["public_copy_labels"]


def public_copy_labels(locale: str) -> tuple[PageLabels, str]:
    """The labels of the page and the mention of a partial copy, in `locale`."""
    labels = replace(
        page_labels(locale), pdf_attached=i18n.translate("publication.copy.pdf_block", locale)
    )
    return labels, i18n.translate("publication.copy.excerpt", locale)
