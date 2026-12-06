"""Redeeming a download link (E3.5; SECURITY_MODEL §12.5, SEC-10). No rights check here: the module
that owns the resource decided when it issued the link; the link is a bearer capability of 60 s
(`domain.download`). Every failure is the same `404`."""

from __future__ import annotations

from typing import Annotated, cast
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.storage.domain.keys_provider import KeyProvider
from kimoko.modules.storage.domain.object_store import ObjectStore
from kimoko.modules.storage.services.downloads import FileDownloads
from kimoko.modules.storage.services.organization_keys import OrganizationKeys

router = APIRouter(tags=["files"])


def _state(request: Request, name: str) -> object:
    found = getattr(request.app.state, name, None)
    if found is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return found  # set by `build_app`; cast where it is read


def downloads(request: Request) -> FileDownloads:
    store = cast(ObjectStore, _state(request, "object_store"))
    provider = cast(KeyProvider, _state(request, "key_provider"))
    return FileDownloads(store, OrganizationKeys(provider))


Downloads = Annotated[FileDownloads, Depends(downloads)]


@router.get(
    "/files/content/{token}",
    summary="Lire un fichier privé avec un lien signé de 60 secondes",
    description="Le fichier est déchiffré en flux. Type réel, `X-Content-Type-Options: nosniff` ; "
    "`attachment` sauf images et PDF (`inline` avec `Content-Security-Policy: sandbox`). "
    "Lien invalide, expiré ou fichier non sain : `404`.",
    response_class=StreamingResponse,
)
async def read_file(token: str, request: Request, service: Downloads) -> StreamingResponse:
    sessions = cast(async_sessionmaker[AsyncSession], _state(request, "sessions"))
    organization_id = service.organization_of(token)
    async with UnitOfWork(sessions, DbScope.for_organization(organization_id)) as uow:
        opened = await service.open(uow, token)
    quoted = quote(opened.filename or "fichier", safe="")
    disposition = "inline" if opened.inline else "attachment"
    headers = {
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quoted}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    if opened.inline:
        headers["Content-Security-Policy"] = "sandbox"
    return StreamingResponse(opened.stream(), media_type=opened.file.media_type, headers=headers)
