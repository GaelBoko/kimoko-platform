"""Archiving endpoints (API_SPECIFICATION.md §9). No rights rule here: the service reads the draft
with the rights in the query (`404`) then checks `page.archive` (`403`)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from kimoko.core import i18n
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.archiving.schemas import ArchivePreviewOut, CheckOut, PreviewFileOut
from kimoko.modules.archiving.services.preview import PageArchiveService, message_of
from kimoko.modules.identity.api import access_policy

router = APIRouter(tags=["archiving"])

Policy = Annotated[AccessPolicy, Depends(access_policy)]


def archive_service(request: Request) -> PageArchiveService:
    service: PageArchiveService | None = getattr(request.app.state, "page_archive", None)
    if service is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return service


Service = Annotated[PageArchiveService, Depends(archive_service)]


@router.post(
    "/pages/{page_id}/archive:preview",
    response_model=ArchivePreviewOut,
    summary="Contrôles, aperçu et jeton d'archivage d'une page (P3)",
    description="Aucune écriture métier. `200` même si des contrôles échouent. `archive_token` "
    "seulement si tous les contrôles sont `passed` (INV-11) ; l'aperçu est la représentation "
    "qui sera scellée (R5). `503 PREVIEW_TIMEOUT` au-delà de 10 s.",
)
async def preview_archive(
    page_id: UUID, request: Request, policy: Policy, service: Service
) -> ArchivePreviewOut:
    locale = i18n.negotiate_locale(request.headers.get("accept-language"))
    result = await service.preview(policy, page_id, locale=locale)
    value = result.preview
    link = None
    if value.preview is not None:
        url = str(request.app.url_path_for("read_file", token=value.preview.download_token))
        link = PreviewFileOut(
            pdf_url=url,
            expires_at=value.preview.expires_at,
            sha256=value.preview.sha256,
            page_count=value.preview.page_count,
        )
    return ArchivePreviewOut(
        page_id=value.page_id,
        next_number=value.next_number,
        checks=[
            CheckOut(
                code=c.code,
                outcome=c.outcome.value,
                message=message_of(c, locale),
                block_ids=list(c.block_ids) or None,
            )
            for c in value.checks
        ],
        can_archive=value.can_archive,
        preview=link,
        archive_token=value.archive_token,
        token_expires_at=value.token_expires_at,
        warning_text=i18n.translate("archiving.preview.warning", locale),
    )
