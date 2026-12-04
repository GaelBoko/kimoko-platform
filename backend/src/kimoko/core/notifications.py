"""In-app notifications: writing side (DB-20; DATABASE_DESIGN.md §13.5; E2.6).

A module that must tell a member something (H-03 "the author is notified", imports, withdrawals)
declares its kind once with `notification_kind("publication_needs_correction")`, then calls
`Notifier().notify(uow, ...)` **inside the transaction of its operation**, like `Outbox.add`:
the notification exists if and only if the operation is committed.

A notification holds identifiers and i18n parameters only (`params`, checked like the journal
details: snake_case keys, no forbidden key, small), never content: the screen that shows it
reads the object with the reader's rights (SECURITY_MODEL.md §8). The producer only notifies
someone who may read the object it names.

Reading and marking read: `identity` (`GET /notifications`, `POST /notifications/{id}/read`).

E-mail copy (E2.6b, DEP-06; H-31, ADR 0020): each kind says whether it is also sent by e-mail
(`NotificationKind.email`, default of the catalogue); an organisation overrides it per kind with
the boolean setting `notifications.email.<kind>` (DOMAIN_MODEL.md §14). `notify` writes the event
`NotificationCreated` in the same transaction; the handler `identity.on_notification_created`
(`worker-default`) reads the setting at send time and sends the e-mail through the SMTP relay.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final
from uuid import UUID

from sqlalchemy import text

from kimoko.core import clock, ids
from kimoko.core.audit import AuditActor, InvalidAuditEntryError, check_details
from kimoko.core.db import UnitOfWork
from kimoko.core.events import DomainEvent, Outbox
from kimoko.core.hashing import JsonValue

MAX_PARAMS_BYTES: Final = 2048
# H-31 (ADR 0020): per-organisation override of the e-mail copy of a kind.
EMAIL_SETTING_PREFIX: Final = "notifications.email."
_CODE: Final = re.compile(r"^[a-z][a-z0-9_]{0,62}$")

_INSERT = text(
    "INSERT INTO app.notification (id, organization_id, user_id, kind, object_type, object_id,"
    " params, created_at) VALUES (:id, :organization_id, :user_id, :kind, :object_type,"
    " :object_id, CAST(:params AS jsonb), :created_at)"
)


class InvalidNotificationError(ValueError):
    """A programming error: unknown kind, malformed code, content in the parameters…"""


@dataclass(frozen=True, slots=True)
class NotificationKind:
    code: str
    # H-31: default of the catalogue for the e-mail copy, overridden per organisation.
    email: bool = False

    @property
    def email_setting(self) -> str:
        return f"{EMAIL_SETTING_PREFIX}{self.code}"


@dataclass(frozen=True, kw_only=True, slots=True)
class NotificationCreated(DomainEvent):
    """A notification was written: its e-mail copy may be due (E2.6b; identifiers only)."""

    event_type = "NotificationCreated"
    aggregate_type = "notification"
    aggregate_field = "notification_id"

    notification_id: UUID


_KINDS: dict[str, NotificationKind] = {}


def notification_kind(code: str, *, email: bool = False) -> NotificationKind:
    """Declare a kind (once per code, at import time of the producing module).

    Declare it in a module the workers import (`handlers.py`, `tasks.py` or what they import):
    the e-mail handler refuses a kind it does not know, and the job stays visible as failed.
    """
    if not _CODE.fullmatch(code):
        raise InvalidNotificationError(f"invalid notification kind: {code!r}")
    if code in _KINDS:
        raise InvalidNotificationError(f"notification kind declared twice: {code}")
    kind = NotificationKind(code, email)
    _KINDS[code] = kind
    return kind


def email_enabled(kind: NotificationKind, settings: Mapping[str, object]) -> bool:
    """H-31: the organisation's boolean `notifications.email.<kind>`, else the catalogue's."""
    value = settings.get(kind.email_setting)
    return value if isinstance(value, bool) else kind.email


def notification_kinds() -> dict[str, NotificationKind]:
    return dict(_KINDS)


def forget_notification_kind(code: str) -> None:
    """Tests only: undo a declaration."""
    _KINDS.pop(code, None)


class Notifier:
    """Writes notifications, and their `NotificationCreated` event, in the transaction of a
    `UnitOfWork` (stateless, injectable)."""

    def __init__(self, outbox: Outbox | None = None) -> None:
        self._outbox = outbox or Outbox()

    async def notify(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        *,
        recipient: UUID,
        kind: NotificationKind,
        object_type: str,
        object_id: UUID,
        params: Mapping[str, JsonValue] | None = None,
    ) -> UUID:
        organization_id = uow.scope.organization_id
        if organization_id is None:  # platform or personal scope
            raise InvalidNotificationError("A notification belongs to an organisation transaction")
        if _KINDS.get(kind.code) is not kind:
            raise InvalidNotificationError(f"notification kind not declared: {kind.code}")
        if not _CODE.fullmatch(object_type):
            raise InvalidNotificationError(f"invalid object type: {object_type!r}")
        values = dict(params or {})
        try:
            check_details(values, MAX_PARAMS_BYTES)
        except InvalidAuditEntryError as exc:
            raise InvalidNotificationError(str(exc)) from None
        notification_id = ids.new_id()
        await uow.session.execute(
            _INSERT,
            {
                "id": notification_id,
                "organization_id": organization_id,
                "user_id": recipient,
                "kind": kind.code,
                "object_type": object_type,
                "object_id": object_id,
                "params": json.dumps(values, ensure_ascii=False),
                "created_at": clock.now(),
            },
        )
        await self._outbox.add(uow, actor, NotificationCreated(notification_id=notification_id))
        return notification_id
