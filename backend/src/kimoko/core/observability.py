"""Technical logs, tracing and correlation (ARCH-03, SEC-06, DEPLOYMENT.md §18).

- JSON logs on stdout through `structlog`, for Kimoko loggers and the standard library alike
  (uvicorn, SQLAlchemy, Procrastinate), with timestamp (`core.clock`), level, service,
  `request_id`.
- A filter removes every forbidden field (documentary content, titles, names of persons,
  e-mails, tokens, secrets, bodies, search queries) and, in `strict` mode (tests), refuses the
  event outright so that the faulty call is fixed (SEC-06).
- HTTP access is logged by `CorrelationMiddleware` with the path **without** its query string:
  uvicorn's access log is disabled because it would print search terms (DEP-10).
- OpenTelemetry tracing exports only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set (E13).
"""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import Mapping, MutableMapping
from typing import Any, Final, TextIO

import structlog
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from kimoko.core import clock, correlation

# Exact keys (lower case) never allowed in a log event (SECURITY_MODEL.md §11, SEC-06).
FORBIDDEN_KEYS: Final = frozenset(
    {
        "text",
        "content",
        "title",
        "subject_label",
        "email",
        "authorization",
        "token",
        "password",
        "secret",
        "cookie",
        "set_cookie",
        "body",
        "request_body",
        "response_body",
        "query",
        "query_string",
        "q",
        "search",
        "excerpt",
        "transcript",
        "ocr_text",
        "display_name",
        "full_name",
        "first_name",
        "last_name",
        "access_key",
        "secret_key",
        "private_key",
        "api_key",
    }
)
# Suffixes covering derived names (`archive_token`, `contact_email`, `page_title`...).
FORBIDDEN_SUFFIXES: Final = (
    "_token",
    "_password",
    "_secret",
    "_email",
    "_content",
    "_text",
    "_title",
    "_body",
    "_cookie",
    "_query",
)
REDACTED_MARKER: Final = "redacted_fields"

# Keys of a structlog event that are part of the log envelope, not of its payload.
_ENVELOPE: Final = frozenset({"event", "level", "timestamp", "service", "request_id", "logger"})

Event = MutableMapping[str, Any]  # structlog's own event type: values are arbitrary by nature


class ForbiddenLogField(ValueError):
    """A log event carried a forbidden field (strict mode)."""


def is_forbidden_key(key: str) -> bool:
    lowered = key.lower()
    return lowered in FORBIDDEN_KEYS or lowered.endswith(FORBIDDEN_SUFFIXES)


def _scrub(value: object, path: str, removed: list[str]) -> object:
    if isinstance(value, Mapping):
        kept: dict[str, object] = {}
        for key, item in value.items():
            child = f"{path}.{key}" if path else str(key)
            if is_forbidden_key(str(key)):
                removed.append(child)
            else:
                kept[str(key)] = _scrub(item, child, removed)
        return kept
    if isinstance(value, list | tuple):
        return [_scrub(item, path, removed) for item in value]
    return value


class ForbiddenFieldFilter:
    """structlog processor: removes forbidden fields; raises instead when `strict`."""

    def __init__(self, *, strict: bool) -> None:
        self.strict = strict

    def __call__(self, logger: object, method_name: str, event_dict: Event) -> Event:
        removed: list[str] = []
        cleaned: Event = {}
        for key, value in event_dict.items():
            if key in _ENVELOPE:
                cleaned[key] = value
            elif is_forbidden_key(key):
                removed.append(key)
            else:
                cleaned[key] = _scrub(value, key, removed)
        if removed:
            if self.strict:
                raise ForbiddenLogField(f"forbidden log fields: {', '.join(sorted(removed))}")
            cleaned[REDACTED_MARKER] = sorted(removed)
        return cleaned


def _add_timestamp(logger: object, method_name: str, event_dict: Event) -> Event:
    event_dict["timestamp"] = clock.now().isoformat().replace("+00:00", "Z")
    return event_dict


def _add_request_id(logger: object, method_name: str, event_dict: Event) -> Event:
    request_id = correlation.current_request_id()
    if request_id is not None:
        event_dict.setdefault("request_id", request_id)
    return event_dict


def _exception_type_only(logger: object, method_name: str, event_dict: Event) -> Event:
    """Replace `exc_info` by the exception type: messages and tracebacks may quote content."""
    exc_info = event_dict.pop("exc_info", None)
    if exc_info:
        if exc_info is True:
            exc_info = sys.exc_info()
        if isinstance(exc_info, BaseException):
            event_dict["exception_type"] = type(exc_info).__name__
        elif isinstance(exc_info, tuple) and exc_info[0] is not None:
            event_dict["exception_type"] = exc_info[0].__name__
    event_dict.pop("stack_info", None)
    return event_dict


def build_processors(service: str, *, strict: bool) -> list[structlog.typing.Processor]:
    """Processors shared by structlog and standard-library records, before rendering."""

    def add_service(logger: object, method_name: str, event_dict: Event) -> Event:
        event_dict["service"] = service
        return event_dict

    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        _add_timestamp,
        add_service,
        _add_request_id,
        _exception_type_only,
        ForbiddenFieldFilter(strict=strict),
    ]


def configure_logging(
    service: str, *, level: str = "INFO", strict: bool = False, stream: TextIO | None = None
) -> None:
    """JSON logs on stdout (or `stream`) for structlog and the standard library, idempotent."""
    shared = build_processors(service, strict=strict)
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(),
        ],
    )
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(formatter)
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # Never log raw URLs with their query string (search terms, DEP-10).
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False
    access.disabled = True
    # HTTP clients log full URLs, query strings included, at INFO.
    for client in ("httpx", "httpcore"):
        logging.getLogger(client).setLevel(logging.WARNING)


def configure_tracing(service: str, endpoint: str | None) -> TracerProvider:
    """Tracer provider; spans leave the process only when an OTLP endpoint is configured."""
    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    if endpoint:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)
    return provider


def route_template(scope: Scope) -> str | None:
    """Route template when routed (`/api/v1/pages/{page_id}`), never the query string.

    Included routers keep their routes' paths relative to the router prefix: the prefix is
    restored from the leading segments of the request path, which are literal. Unrouted
    requests (404) log the raw path, without its query string.
    """
    path = scope.get("path")
    template = getattr(scope.get("route"), "path", None)
    if not isinstance(template, str) or not template.startswith("/") or not path:
        return path
    if ":path}" in template:
        # A path convertor spans several segments: the prefix cannot be located.
        return template
    parts = str(path).split("/")
    prefix = "/".join(parts[: max(len(parts) - template.count("/"), 0)])
    return prefix + template


class CorrelationMiddleware:
    """ASGI middleware: `X-Request-Id` accepted or generated, bound, returned, access log."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._log = structlog.get_logger("kimoko.http")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = None
        for name, value in scope.get("headers", ()):
            if name == b"x-request-id":
                incoming = value.decode("latin-1")
                break
        request_id = correlation.accept_or_generate(incoming)
        token = correlation.bind_request_id(request_id)
        status = 500
        started = time.perf_counter()

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-Id"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            self._log.info(
                "http_request",
                method=scope.get("method"),
                path=route_template(scope),
                status=status,
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
            )
            correlation.reset_request_id(token)
