"""How a seal and the citation of an archived page are shown (API_SPECIFICATION.md §7): the same
for the answer of the archiving and for every later read of the page."""

from __future__ import annotations

from datetime import datetime

from kimoko.core import i18n
from kimoko.modules.documents.schemas import CitationOut, SealOut, SignatoryOut
from kimoko.modules.documents.services.common import PageSeal

__all__ = ["citation_out", "citation_text", "seal_out"]


def seal_out(seal: PageSeal) -> SealOut:
    return SealOut(
        sealed_hash=seal.sealed_hash,
        sealed_hash_short=seal.sealed_hash[:8],
        archived_at=seal.sealed_at,
        archived_by=SignatoryOut(
            id=seal.signatory_id,
            display_name=seal.signatory_name,
            orcid=seal.signatory_orcid,
        ),
        manifest_version=seal.manifest_version,
    )


def citation_text(archived_at: datetime, *, title: str, number: int, locale: str) -> str:
    """« Mouyondzi, page 12, archivée le 23/11/2026 » (the date of the archiving, in UTC)."""
    day = archived_at.date()
    shown = day.strftime("%d/%m/%Y") if locale == "fr" else day.isoformat()
    return i18n.translate("archiving.citation", locale, title=title, number=number, date=shown)


def citation_out(seal: PageSeal, *, title: str, number: int, locale: str) -> CitationOut:
    text = citation_text(seal.sealed_at, title=title, number=number, locale=locale)
    return CitationOut(text=text, public_identifier=None)
