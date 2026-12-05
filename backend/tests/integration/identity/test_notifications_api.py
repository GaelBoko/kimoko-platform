"""Notifications through the real private application (DB-20, E2.6; INV-4, INV-5, SEC-06).

Written by `core.notifications.Notifier` in an organisation transaction, as a producer will;
read by `GET /notifications` and marked by `POST /notifications/{id}/read` under the RLS of the
active organisation and the restrictive `notification_recipient`. Then the guarantees of the
table, as `app_rw`: read once, purge of old read notifications only.
"""

from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

import asyncpg
import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.notifications import (
    InvalidNotificationError,
    NotificationKind,
    Notifier,
    forget_notification_kind,
    notification_kind,
)
from kimoko.main_api import PREFIX
from kimoko.modules.identity.services.notifications import NotificationCleanup
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity import test_members_api
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _grant, _headers, _user_id

pytestmark = pytest.mark.docker

client = test_members_api.client

# Canary (CLAUDE.md §11): a parameter of Ben's notification that nobody else may ever see.
CANARY = "canari-e26-notification"
OBJECT = UUID("0193a1b2-0000-7000-8000-0000000026a1")
PRODUCER = AuditActor.system_actor("system:test-producer")


@pytest.fixture
def kind() -> Iterator[NotificationKind]:
    declared = notification_kind("test_needs_attention")
    yield declared
    forget_notification_kind(declared.code)


@pytest.fixture
async def people(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
) -> dict[str, UUID]:
    """B: Ada and Ben (authors); C: Cleo, author, also Ben's colleague in C."""
    pg = kimoko_postgres_at_head
    users = {s: await _user_id(sessions, s) for s in ("sub-ada", "sub-ben", "sub-cleo")}
    await _grant(pg, ORG_B, users["sub-ada"], "author")
    await _grant(pg, ORG_B, users["sub-ben"], "author")
    await _grant(pg, ORG_C, users["sub-ben"], "author")
    await _grant(pg, ORG_C, users["sub-cleo"], "author")
    return users


async def _notify(
    sessions: async_sessionmaker[AsyncSession],
    org: UUID,
    recipient: UUID,
    kind: NotificationKind,
    **params: str,
) -> UUID:
    async with UnitOfWork(sessions, DbScope.for_organization(org)) as uow:
        return await Notifier().notify(
            uow,
            PRODUCER,
            recipient=recipient,
            kind=kind,
            object_type="document",
            object_id=OBJECT,
            params=params,
        )


async def _list(client: httpx.AsyncClient, token: str, org: UUID, **query: str) -> httpx.Response:
    return await client.get(f"{PREFIX}/notifications", params=query, headers=_headers(token, org))


async def test_a_member_lists_their_notifications_newest_first(
    client: httpx.AsyncClient,
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    kind: NotificationKind,
):
    first = await _notify(sessions, ORG_B, people["sub-ben"], kind, step="first")
    second = await _notify(sessions, ORG_B, people["sub-ben"], kind, step="second")

    response = await _list(client, "sub-ben", ORG_B)
    assert response.status_code == 200
    body = response.json()
    assert body["next_cursor"] is None
    items = body["items"]
    assert {item["id"] for item in items} == {str(first), str(second)}
    dates = [i["created_at"] for i in items]
    assert dates == sorted(dates, reverse=True)
    assert items[0].keys() == {
        "id",
        "kind",
        "object_type",
        "object_id",
        "params",
        "created_at",
        "read_at",
    }
    assert {(i["kind"], i["object_type"], i["object_id"], i["read_at"]) for i in items} == {
        ("test_needs_attention", "document", str(OBJECT), None)
    }


async def test_the_list_pages_by_cursor_and_filters_unread(
    client: httpx.AsyncClient,
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    kind: NotificationKind,
):
    created = {await _notify(sessions, ORG_B, people["sub-ben"], kind) for _ in range(3)}
    page = (await _list(client, "sub-ben", ORG_B, limit="2")).json()
    assert len(page["items"]) == 2
    rest = (await _list(client, "sub-ben", ORG_B, limit="2", cursor=page["next_cursor"])).json()
    assert rest["next_cursor"] is None
    seen = [UUID(i["id"]) for i in page["items"] + rest["items"]]
    assert sorted(seen) == sorted(created)

    read = seen[0]
    marked = await client.post(
        f"{PREFIX}/notifications/{read}/read", headers=_headers("sub-ben", ORG_B)
    )
    assert marked.status_code == 204
    unread = (await _list(client, "sub-ben", ORG_B, unread="true")).json()["items"]
    assert {UUID(i["id"]) for i in unread} == created - {read}
    # A cursor of one filter is refused by the other (bound to endpoint, user, filter).
    bad = await _list(client, "sub-ben", ORG_B, unread="true", cursor=page["next_cursor"])
    assert (bad.status_code, bad.json()["code"]) == (400, "INVALID_CURSOR")


async def test_marking_read_keeps_the_first_date(
    client: httpx.AsyncClient,
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    kind: NotificationKind,
):
    notification = await _notify(sessions, ORG_B, people["sub-ben"], kind)
    url = f"{PREFIX}/notifications/{notification}/read"
    assert (await client.post(url, headers=_headers("sub-ben", ORG_B))).status_code == 204
    [item] = (await _list(client, "sub-ben", ORG_B)).json()["items"]
    assert item["read_at"] is not None
    assert (await client.post(url, headers=_headers("sub-ben", ORG_B))).status_code == 204
    [again] = (await _list(client, "sub-ben", ORG_B)).json()["items"]
    assert again["read_at"] == item["read_at"]


async def test_nobody_else_sees_or_marks_a_notification(
    client: httpx.AsyncClient,
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    kind: NotificationKind,
):
    notification = await _notify(sessions, ORG_B, people["sub-ben"], kind, ref=CANARY)
    url = f"{PREFIX}/notifications/{notification}/read"
    # Another member of B, Ben himself in C, and Cleo in C: nothing, and 404 (INV-5).
    for token, org in (("sub-ada", ORG_B), ("sub-ben", ORG_C), ("sub-cleo", ORG_C)):
        listed = await _list(client, token, org)
        assert listed.status_code == 200
        assert listed.json()["items"] == []
        assert CANARY not in listed.text
        refused = await client.post(url, headers=_headers(token, org))
        assert refused.status_code == 404
    # Cleo cannot even ask for B's list: not a member of B.
    assert (await _list(client, "sub-cleo", ORG_B)).status_code == 404
    unknown = await client.post(
        f"{PREFIX}/notifications/{OBJECT}/read", headers=_headers("sub-ben", ORG_B)
    )
    assert unknown.status_code == 404
    [own] = (await _list(client, "sub-ben", ORG_B)).json()["items"]
    assert (own["params"], own["read_at"]) == ({"ref": CANARY}, None)


async def test_notifications_need_an_authenticated_member(client: httpx.AsyncClient):
    assert (await client.get(f"{PREFIX}/notifications")).status_code == 401


# --- Writing side (core.notifications) -------------------------------------------------------


async def test_the_notifier_refuses_content_and_unknown_kinds(
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    kind: NotificationKind,
):
    ben = people["sub-ben"]
    with pytest.raises(InvalidNotificationError):
        await _notify(sessions, ORG_B, ben, NotificationKind("never_declared"))
    with pytest.raises(InvalidNotificationError):  # SEC-06: no address in the parameters
        await _notify(sessions, ORG_B, ben, kind, email="ben@example.org")
    with pytest.raises(InvalidNotificationError):
        await _notify(sessions, ORG_B, ben, kind, title="x" * 3000)
    with pytest.raises(InvalidNotificationError):
        async with UnitOfWork(sessions, DbScope.for_platform()) as uow:
            await Notifier().notify(
                uow, PRODUCER, recipient=ben, kind=kind, object_type="document", object_id=OBJECT
            )
    with pytest.raises(InvalidNotificationError):
        notification_kind("test_needs_attention")  # declared twice


# --- Table guarantees, as app_rw ---------------------------------------------------------------


async def _app_rw(pg: KimokoPostgres, org: UUID, user: UUID | None) -> asyncpg.Connection:
    conn = await asyncpg.connect(pg.dsn("app_rw", "kimoko_private"))
    await conn.execute(
        "SELECT set_config('app.current_org_id', $1, false),"
        " set_config('app.current_user_id', $2, false)",
        str(org),
        "" if user is None else str(user),
    )
    return conn


async def test_a_notification_is_read_once_and_only_old_read_ones_are_purged(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    kind: NotificationKind,
):
    pg = kimoko_postgres_at_head
    ben = people["sub-ben"]
    fresh = await _notify(sessions, ORG_B, ben, kind)
    old = await _notify(sessions, ORG_B, ben, kind)
    old_c = await _notify(sessions, ORG_C, ben, kind)
    owner = await owner_connection(pg)
    try:
        for org, notification in ((ORG_B, old), (ORG_C, old_c)):
            await owner.execute("SELECT set_config('app.current_org_id', $1, false)", str(org))
            await owner.execute(
                "UPDATE app.notification SET created_at = now() - interval '200 days',"
                " read_at = now() - interval '190 days' WHERE id = $1",
                notification,
            )
    finally:
        await owner.close()

    conn = await _app_rw(pg, ORG_B, ben)
    try:
        with pytest.raises(asyncpg.RaiseError, match="notification_already_read"):
            await conn.execute("UPDATE app.notification SET read_at = now() WHERE id = $1", old)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("UPDATE app.notification SET kind = 'other' WHERE id = $1", fresh)
        with pytest.raises(asyncpg.RaiseError, match="notification_not_expired"):
            await conn.execute("DELETE FROM app.notification WHERE id = $1", fresh)
    finally:
        await conn.close()

    assert await NotificationCleanup(sessions).run() == 2
    remaining: set[UUID] = set()
    for org in (ORG_B, ORG_C):
        conn = await _app_rw(pg, org, None)  # a worker: the whole organisation
        try:
            remaining |= {row["id"] for row in await conn.fetch("SELECT id FROM app.notification")}
        finally:
            await conn.close()
    assert remaining == {fresh}
