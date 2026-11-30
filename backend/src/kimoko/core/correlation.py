"""Correlation identifier of the current request or task (API_SPECIFICATION.md §2, `X-Request-Id`).

Set by the HTTP middleware of `core.observability`, copied into task payloads, read by
`core.errors` (problem+json `request_id`) and by the log processors.
"""

from __future__ import annotations

import re
from contextvars import ContextVar, Token

from kimoko.core import ids

# Accepted from clients: short, printable, no separators that could forge log lines.
_ACCEPTED = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")

_request_id: ContextVar[str | None] = ContextVar("kimoko_request_id", default=None)


def new_request_id() -> str:
    return f"req_{ids.new_id().hex}"


def accept_or_generate(candidate: str | None) -> str:
    """Keep a well-formed `X-Request-Id` from the client, otherwise generate one."""
    if candidate is not None and _ACCEPTED.fullmatch(candidate):
        return candidate
    return new_request_id()


def current_request_id() -> str | None:
    return _request_id.get()


def bind_request_id(value: str | None) -> Token[str | None]:
    """Bind for the current context; returns a token for `reset_request_id`."""
    return _request_id.set(value)


def reset_request_id(token: Token[str | None]) -> None:
    _request_id.reset(token)
