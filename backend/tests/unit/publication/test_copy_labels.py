"""Words printed on a partial public copy (E11.2c2; H-16; ADR 0070)."""

from __future__ import annotations

import dataclasses

import pytest

from kimoko.core import i18n
from kimoko.modules.archiving.api import page_labels
from kimoko.modules.publication.services.copy_labels import public_copy_labels

WORDS = {
    "fr": ("Extrait — blocs publiés", "Fichier PDF publié à part"),
    "en": ("Excerpt — published blocks", "PDF file published separately"),
}


@pytest.mark.parametrize("locale", ["fr", "en"])
def test_the_pdf_heading_says_published_apart_and_the_rest_is_the_archived_words(
    locale: str,
) -> None:
    labels, excerpt = public_copy_labels(locale)
    expected_excerpt, expected_pdf = WORDS[locale]
    assert excerpt == expected_excerpt
    assert labels.pdf_attached == expected_pdf
    archived = page_labels(locale)
    assert labels.pdf_attached != archived.pdf_attached
    assert dataclasses.replace(labels, pdf_attached=archived.pdf_attached) == archived


@pytest.mark.parametrize("locale", ["fr", "en"])
def test_both_keys_are_in_both_catalogues(locale: str) -> None:
    keys = i18n.catalogue_keys(locale)
    assert {"publication.copy.excerpt", "publication.copy.pdf_block"} <= set(keys)
