"""The single conversion of errors into `application/problem+json` (ARCHITECTURE.md §8.1).

Installed on both FastAPI applications. Unexpected exceptions become `500 INTERNAL_ERROR`
without any detail; they are logged with the request identifier only.
"""

from __future__ import annotations

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from kimoko.core import i18n
from kimoko.core.errors import (
    PROBLEM_CONTENT_TYPE,
    ErrorCode,
    FieldError,
    KimokoError,
    to_problem,
)

_log = structlog.get_logger("kimoko.errors")

_HTTP_STATUS_CODES = {
    401: ErrorCode.UNAUTHENTICATED,
    404: ErrorCode.NOT_FOUND,
    413: ErrorCode.PAYLOAD_TOO_LARGE,
    415: ErrorCode.UNSUPPORTED_MEDIA_TYPE,
    429: ErrorCode.RATE_LIMITED,
    503: ErrorCode.SERVICE_UNAVAILABLE,
}
_JSON_ERROR_TYPES = frozenset({"json_invalid", "json_type"})


def _locale(request: Request) -> str:
    return i18n.negotiate_locale(request.headers.get("accept-language"))


def problem_response(
    request: Request, error: KimokoError, *, status: int | None = None
) -> JSONResponse:
    body = to_problem(error, locale=_locale(request), instance=request.url.path, status=status)
    headers: dict[str, str] = {}
    retry_after = error.extensions.get("retry_after")
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    if error.code is ErrorCode.UNAUTHENTICATED:
        # API_SPECIFICATION §3.1 (RFC 6750 §3): the PWA refreshes its token and replays.
        headers["WWW-Authenticate"] = 'Bearer error="invalid_token"'
    return JSONResponse(
        body, status_code=int(str(body["status"])), media_type=PROBLEM_CONTENT_TYPE, headers=headers
    )


async def _kimoko_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, KimokoError)
    return problem_response(request, exc)


def _field_path(loc: tuple[int | str, ...]) -> str:
    # ("body", "title") -> "title" ; ("query", "limit") -> "limit"
    parts = [str(p) for p in loc[1:]] if len(loc) > 1 else [str(p) for p in loc]
    return ".".join(parts)


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    raw = exc.errors()
    if any(err.get("type") in _JSON_ERROR_TYPES for err in raw):
        return problem_response(request, KimokoError(ErrorCode.MALFORMED_REQUEST))
    locale = _locale(request)
    field_errors = []
    for err in raw:
        code = "REQUIRED" if err.get("type") == "missing" else "INVALID"
        # Never echo the submitted value (`input`): it may be documentary content.
        field_errors.append(
            FieldError(
                field=_field_path(tuple(err.get("loc", ()))),
                code=code,
                message=i18n.translate(f"validation.{code}", locale),
            )
        )
    return problem_response(
        request, KimokoError(ErrorCode.VALIDATION_ERROR, field_errors=field_errors)
    )


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    status = exc.status_code
    code = _HTTP_STATUS_CODES.get(
        status, ErrorCode.INTERNAL_ERROR if status >= 500 else ErrorCode.MALFORMED_REQUEST
    )
    return problem_response(request, KimokoError(code), status=status)


async def _unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # Exception type only: messages may contain SQL parameters or content (SEC-06).
    _log.error("unhandled_exception", exception_type=type(exc).__name__)
    return problem_response(request, KimokoError(ErrorCode.INTERNAL_ERROR))


def install_problem_handlers(app: FastAPI) -> None:
    app.add_exception_handler(KimokoError, _kimoko_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unexpected_error)
