"""How a seal and the citation of an archived page are shown (API_SPECIFICATION.md §7): the same
for the answer of the archiving and for every later read of the page."""

from __future__ import annotations

from kimoko.core import i18n
from kimoko.modules.documents.schemas import CitationOut, SealOut, SignatoryOut
from kimoko.modules.documents.services.common import PageSeal

__all__ = ["citation_out", "seal_out"]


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


def citation_out(seal: PageSeal, *, title: str, number: int, locale: str) -> CitationOut:
    day = seal.sealed_at.date()
    shown = day.strftime("%d/%m/%Y") if locale == "fr" else day.isoformat()
    return CitationOut(
        text=i18n.translate("archiving.citation", locale, title=title, number=number, date=shown),
        public_identifier=None,
    )
