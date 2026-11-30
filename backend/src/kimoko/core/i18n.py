"""Server-side message catalogues (H-16): French by default, English second.

Messages are addressed by stable keys (`errors.PAGE_SEALED.title`), like the client catalogues of
`frontend/packages/i18n`, so that the same vocabulary (glossary, CLAUDE.md §15) is used on both
sides. Catalogues are JSON files in `core/locales/`, loaded once.
"""

from __future__ import annotations

import json
from functools import cache
from importlib import resources
from typing import Final

DEFAULT_LOCALE: Final = "fr"
SUPPORTED_LOCALES: Final = ("fr", "en")


@cache
def _catalogue(locale: str) -> dict[str, str]:
    text = resources.files("kimoko.core").joinpath("locales", f"{locale}.json").read_text("utf-8")
    data = json.loads(text)
    if not isinstance(data, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in data.items()
    ):
        raise ValueError(f"Catalogue {locale}.json must be a flat object of strings")
    return data


def catalogue_keys(locale: str) -> frozenset[str]:
    return frozenset(_catalogue(locale))


def has_message(key: str, locale: str = DEFAULT_LOCALE) -> bool:
    return key in _catalogue(locale)


def translate(key: str, locale: str = DEFAULT_LOCALE, /, **params: object) -> str:
    """Message for `key` in `locale`, falling back to French, then to the key itself.

    Parameters are substituted with `str.format` (`{number}`). Never pass documentary content
    of a resource the reader may not access (API_SPECIFICATION.md §4).
    """
    lang = locale if locale in SUPPORTED_LOCALES else DEFAULT_LOCALE
    template = _catalogue(lang).get(key) or _catalogue(DEFAULT_LOCALE).get(key)
    if template is None:
        return key
    return template.format(**params) if params else template


def negotiate_locale(accept_language: str | None) -> str:
    """Best supported language from an `Accept-Language` header (default `fr`)."""
    if not accept_language:
        return DEFAULT_LOCALE
    ranked: list[tuple[float, int, str]] = []
    for position, part in enumerate(accept_language.split(",")):
        tag, _, params = part.strip().partition(";")
        quality = 1.0
        for param in params.split(";"):
            name, _, value = param.strip().partition("=")
            if name == "q":
                try:
                    quality = float(value)
                except ValueError:
                    quality = 0.0
        primary = tag.strip().split("-")[0].lower()
        if primary in SUPPORTED_LOCALES and quality > 0:
            ranked.append((-quality, position, primary))
    return min(ranked)[2] if ranked else DEFAULT_LOCALE
