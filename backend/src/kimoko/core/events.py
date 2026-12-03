"""Domain events and the transactional outbox (ARCHITECTURE.md §9, §11; DATABASE_DESIGN.md §13.2).

- An event is a past fact, immutable, versioned, carrying identifiers and metadata only
  (DOMAIN_MODEL.md §11): a frozen dataclass deriving from `DomainEvent`, declared here by the
  module that emits it, with its `event_type` (PascalCase, unique), `version` and aggregate.
- `Outbox.add(uow, actor, event)` writes it in the transaction of the business operation, next
  to its journal entry (`core.audit`): no event for a rolled-back operation, no operation without
  its events. The trigger `trg_outbox_notify` wakes the dispatcher at COMMIT.
- Common fields are columns: `id` (= `event_id`), `event_type`, `event_version`, `occurred_at`,
  `organization_id` (the scope of the transaction, NULL for the platform), the actor and the
  `correlation_id` of the current request or task. The payload holds the specific fields.

The dispatcher and the subscriptions arrive with E2.3b; idempotent handlers (`processed_event`)
with E2.4. The tables belong to `core.events`: their SQL lives here.
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Final
from uuid import UUID

from sqlalchemy import text

from kimoko.core import clock, correlation, ids
from kimoko.core.audit import AuditActor, InvalidAuditEntryError, check_details
from kimoko.core.db import UnitOfWork
from kimoko.core.hashing import JsonValue

_EVENT_TYPE: Final = re.compile(r"^[A-Z][A-Za-z0-9]*$")
_AGGREGATE_TYPE: Final = re.compile(r"^[a-z][a-z0-9_]*$")
# Larger than a journal entry: an event may list identifiers (`PublicationPublished.page_ids`).
MAX_PAYLOAD_BYTES: Final = 65536

_REGISTRY: dict[str, type[DomainEvent]] = {}


class InvalidEventError(ValueError):
    """An event the outbox refuses: a defect in the calling code, never a user error."""


# No `slots` on the base: a slotted dataclass is rebuilt, which breaks `super()` in
# `__init_subclass__`. Subclasses may use `slots=True`.
@dataclass(frozen=True, kw_only=True)
class DomainEvent:
    """Base of every domain event. Subclasses set the class variables and declare their fields.

    `aggregate_field` names the field holding the identifier of the aggregate (`page_id`...).
    Fields are identifiers, codes, numbers, booleans, or tuples of those: never content.
    """

    event_type: ClassVar[str]
    version: ClassVar[int] = 1
    aggregate_type: ClassVar[str]
    aggregate_field: ClassVar[str]

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        event_type = cls.__dict__.get("event_type")
        if event_type is None:
            return  # an intermediate base, not a concrete event
        if not _EVENT_TYPE.fullmatch(event_type):
            raise InvalidEventError(f"event_type is PascalCase: {event_type!r}")
        if not _AGGREGATE_TYPE.fullmatch(getattr(cls, "aggregate_type", "")):
            raise InvalidEventError(f"{event_type}: aggregate_type is a snake_case name")
        if cls.version < 1:
            raise InvalidEventError(f"{event_type}: version starts at 1")
        known = _REGISTRY.get(event_type)
        # `@dataclass(slots=True)` rebuilds the class: the rebuilt one replaces the first.
        if known is not None and (known.__module__, known.__qualname__) != (
            cls.__module__,
            cls.__qualname__,
        ):
            raise InvalidEventError(f"event_type declared twice: {event_type}")
        _REGISTRY[event_type] = cls

    @property
    def aggregate_id(self) -> UUID:
        value = getattr(self, self.aggregate_field)
        if not isinstance(value, UUID):
            raise InvalidEventError(f"{self.event_type}.{self.aggregate_field} is a UUID")
        return value

    def payload(self) -> dict[str, JsonValue]:
        """The specific fields, as JSON values (UUIDs as strings, tuples as lists)."""
        return {
            field.name: _json_value(getattr(self, field.name)) for field in dataclasses.fields(self)
        }


def _json_value(value: object) -> JsonValue:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (tuple, list, frozenset)):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (str, int, bool)):
        return value
    raise InvalidEventError(f"event fields are identifiers, codes and numbers: {type(value)}")


def event_class(event_type: str) -> type[DomainEvent]:
    """The class declared for `event_type` (dispatcher and handlers, E2.3b, E2.4)."""
    try:
        return _REGISTRY[event_type]
    except KeyError:
        raise InvalidEventError(f"unknown event_type: {event_type}") from None


def event_types() -> Mapping[str, type[DomainEvent]]:
    return dict(_REGISTRY)


_INSERT = text(
    "INSERT INTO app.outbox_event (id, organization_id, actor_id, actor_system, event_type,"
    " event_version, aggregate_type, aggregate_id, payload, correlation_id, occurred_at)"
    " VALUES (:id, :organization_id, :actor_id, :actor_system, :event_type, :event_version,"
    " :aggregate_type, :aggregate_id, CAST(:payload AS jsonb), :correlation_id, :occurred_at)"
)


class Outbox:
    """Writes events in the transaction of a `UnitOfWork` (stateless, injectable)."""

    async def add(self, uow: UnitOfWork, actor: AuditActor, event: DomainEvent) -> UUID:
        scope = uow.scope
        if scope.personal:
            raise InvalidEventError(
                "No event in the personal scope: open the organisation's transaction"
            )
        if actor.user_id is not None and scope.user_id not in (None, actor.user_id):
            raise InvalidEventError("The actor is not the user of the transaction")
        if _REGISTRY.get(event.event_type) is not type(event):
            raise InvalidEventError(f"event class not registered: {type(event).__name__}")
        payload = event.payload()
        try:
            check_details(payload, MAX_PAYLOAD_BYTES)
        except InvalidAuditEntryError as exc:
            raise InvalidEventError(str(exc)) from None
        event_id = ids.new_id()
        await uow.session.execute(
            _INSERT,
            {
                "id": event_id,
                "organization_id": scope.organization_id,
                "actor_id": actor.user_id,
                "actor_system": actor.system,
                "event_type": event.event_type,
                "event_version": event.version,
                "aggregate_type": event.aggregate_type,
                "aggregate_id": event.aggregate_id,
                "payload": json.dumps(payload, ensure_ascii=False),
                "correlation_id": correlation.current_request_id(),
                "occurred_at": clock.now(),
            },
        )
        return event_id
