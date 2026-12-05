"""Purge of expired invitations, role `app_rw` (E2.4b; ADR 0016, DATABASE_DESIGN.md §4.5).

Only pending invitations past their deadline go, in every organisation; the trigger
`trg_invitation_purge_only` refuses to delete an accepted or still valid one, whoever asks.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.modules.identity.services.invitation_cleanup import InvitationCleanup
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

ORG_A = UUID("0193a1b2-0000-7000-8000-000000000f01")
ORG_B = UUID("0193a1b2-0000-7000-8000-000000000f02")
USER = UUID("0193a1b2-0000-7000-8000-000000000f03")
EXPIRED_A = UUID("0193a1b2-0000-7000-8000-000000000f11")
EXPIRED_B = UUID("0193a1b2-0000-7000-8000-000000000f12")
VALID_A = UUID("0193a1b2-0000-7000-8000-000000000f13")
ACCEPTED_A = UUID("0193a1b2-0000-7000-8000-000000000f14")

_INSERT = (
    "INSERT INTO app.invitation (id, organization_id, email, subject, roles,"
    " created_at, expires_at) VALUES"
    " ($1, $2, $3, 'sub-' || $3, ARRAY['author'], now() - interval '30 days',"
    "  now() + make_interval(days => $4::int))"
)


async def _in_org(conn: asyncpg.Connection, org: UUID) -> None:
    await conn.execute("SELECT set_config('app.current_org_id', $1, false)", str(org))


@pytest.fixture
async def seeded(kimoko_postgres_at_head: KimokoPostgres, sessions: object) -> None:
    owner = await owner_connection(kimoko_postgres_at_head)
    try:
        await owner.execute(
            "INSERT INTO app.organization (id, slug, name, hosting_country) VALUES"
            " ($1, 'purge-a', 'Organisation A', 'CG'), ($2, 'purge-b', 'Organisation B', 'CG')",
            ORG_A,
            ORG_B,
        )
        await owner.execute(
            "INSERT INTO app.app_user (id, keycloak_sub, email, display_name)"
            " VALUES ($1, 'sub-accepted', 'accepted@test.invalid', 'Accepted')",
            USER,
        )
        await _in_org(owner, ORG_A)
        await owner.execute(_INSERT, EXPIRED_A, ORG_A, "a@test.invalid", -1)
        await owner.execute(_INSERT, VALID_A, ORG_A, "v@test.invalid", 1)
        await owner.execute(
            "INSERT INTO app.invitation (id, organization_id, email, subject, roles, status,"
            " created_at, expires_at, accepted_at, accepted_by) VALUES ($1, $2, 'c@test.invalid',"
            " 'sub-c', ARRAY['author'], 'accepted', now() - interval '30 days',"
            " now() - interval '1 day', now() - interval '20 days', $3)",
            ACCEPTED_A,
            ORG_A,
            USER,
        )
        await _in_org(owner, ORG_B)
        await owner.execute(_INSERT, EXPIRED_B, ORG_B, "b@test.invalid", -2)
    finally:
        await owner.close()


@pytest.fixture
async def app_rw(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_rw", "kimoko_private"))
    try:
        yield conn
    finally:
        await conn.close()


async def _remaining(conn: asyncpg.Connection) -> set[UUID]:
    found: set[UUID] = set()
    for org in (ORG_A, ORG_B):
        await _in_org(conn, org)
        found |= {row["id"] for row in await conn.fetch("SELECT id FROM app.invitation")}
    return found


async def test_expired_pending_invitations_are_purged_in_every_organisation(
    sessions: async_sessionmaker[AsyncSession], seeded: None, app_rw: asyncpg.Connection
):
    assert await InvitationCleanup(sessions).run() == 2
    assert await _remaining(app_rw) == {VALID_A, ACCEPTED_A}
    assert await InvitationCleanup(sessions).run() == 0  # nothing left to purge


@pytest.mark.parametrize("invitation", [VALID_A, ACCEPTED_A])
async def test_a_valid_or_accepted_invitation_cannot_be_deleted(
    seeded: None, app_rw: asyncpg.Connection, invitation: UUID
):
    await _in_org(app_rw, ORG_A)
    with pytest.raises(asyncpg.RaiseError, match="invitation_not_expired"):
        await app_rw.execute("DELETE FROM app.invitation WHERE id = $1", invitation)


async def test_another_organisation_s_invitations_are_out_of_reach(
    seeded: None, app_rw: asyncpg.Connection
):
    await _in_org(app_rw, ORG_A)
    assert await app_rw.execute("DELETE FROM app.invitation WHERE id = $1", EXPIRED_B) == "DELETE 0"
