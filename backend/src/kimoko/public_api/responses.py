"""Cacheable JSON responses of the public API (API_SPECIFICATION.md §2, Cache).

`Cache-Control: public, s-maxage=300`, `Surrogate-Key: pub-<publication_id>` (the key the
publisher purges, ADR 0071) and a weak `ETag` on the body; a matching `If-None-Match` answers
`304` without a body.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from typing import Final
from uuid import UUID

from fastapi import Request, Response
from pydantic import BaseModel

__all__ = ["CACHE_CONTROL", "cached_json", "surrogate_key"]

CACHE_CONTROL: Final = "public, s-maxage=300"
_JSON: Final = "application/json"


def surrogate_key(publication_id: UUID) -> str:
    return f"pub-{publication_id}"


def cached_json(
    request: Request, payload: BaseModel, *, publication_ids: Iterable[UUID] = ()
) -> Response:
    body = payload.model_dump_json().encode("utf-8")
    etag = f'W/"{hashlib.sha256(body).hexdigest()[:32]}"'
    headers = {"Cache-Control": CACHE_CONTROL, "ETag": etag}
    keys = " ".join(dict.fromkeys(surrogate_key(p) for p in publication_ids))
    if keys:
        headers["Surrogate-Key"] = keys
    candidates = {tag.strip() for tag in request.headers.get("if-none-match", "").split(",")}
    if etag in candidates or "*" in candidates:
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type=_JSON, headers=headers)
