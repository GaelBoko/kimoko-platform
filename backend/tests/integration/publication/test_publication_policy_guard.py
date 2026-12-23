"""`trg_publication_policy_guard`: a rule of an organisation never weakens the global one
(E10.4b; API-12, INV-11, ADR 0065).

Direct SQL, with `app_rw` and with the owner. The guard compares each new version with the latest
global version of the same code and refuses with a stable message (`P0001`).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Literal
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_B, USERS, set_scope
from tests.invariants._archived import ORG_A, USER_A, connection, fails

pytestmark = pytest.mark.docker

INSERT = (
    "INSERT INTO app.publication_policy (id, code, version, organization_id, name_fr, family,"
    " severity, rejects_definitively, is_active, parameters)"
    " VALUES ($1, $2, $3, $4, 'Règle', $5, $6::app.check_severity, $7, $8, $9::jsonb)"
)


@pytest.fixture(params=["app_rw", "owner"])
def role(request: pytest.FixtureRequest) -> Literal["app_rw", "owner"]:
    return request.param  # type: ignore[no-any-return]


@pytest.fixture
async def conn(
    role: Literal["app_rw", "owner"], kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, role):
        yield opened


def _args(
    code: str,
    family: str,
    severity: str,
    *,
    version: int = 1,
    rejects: bool = False,
    active: bool = True,
    parameters: str = "{}",
    org: UUID | None = ORG_A,
) -> tuple[object, ...]:
    return new_id(), code, version, org, family, severity, rejects, active, parameters


# message, code of a global rule (see DOMAIN_MODEL.md §9.12), and what the organisation sends.
REFUSED = [
    ("policy_unknown_rule", _args("no.such_rule", "quality", "warning")),
    ("policy_family_changed", _args("integrity.hash", "security", "blocking")),
    ("policy_severity_weakened", _args("integrity.hash", "integrity", "warning")),
    ("policy_severity_weakened", _args("integrity.hash", "integrity", "info")),
    ("policy_severity_weakened", _args("privacy.signatures", "privacy", "info")),
    (
        "policy_rejection_weakened",
        _args("security.antivirus", "security", "blocking", rejects=False),
    ),
    ("policy_blocking_disabled", _args("integrity.hash", "integrity", "blocking", active=False)),
    (
        "policy_blocking_disabled",
        _args("security.antivirus", "security", "blocking", rejects=True, active=False),
    ),
    # A rule that is off in phase 1 (DB-27) is not switched on by an organisation.
    (
        "policy_inactive_enabled",
        _args("consent.living_person_sheet", "consent", "blocking", active=True),
    ),
]


@pytest.mark.parametrize(("message", "args"), REFUSED)
async def test_the_guard_refuses_a_weaker_rule(
    conn: asyncpg.Connection, message: str, args: tuple[object, ...]
):
    await fails(conn, message, INSERT, *args)

    count = await conn.fetchval(
        "SELECT count(*) FROM app.publication_policy WHERE organization_id = $1 AND code = $2",
        ORG_A,
        args[1],
    )
    assert count == 0


async def test_a_valid_version_is_accepted_parameters_and_a_higher_severity_included(
    conn: asyncpg.Connection,
):
    # Parameters only.
    await conn.execute(
        INSERT,
        *_args("privacy.pii", "privacy", "blocking", parameters='{"high_confidence": 0.95}'),
    )
    # A warning switched off, a rule hardened: the organisation may be stricter or quieter on a
    # rule that does not block.
    await conn.execute(INSERT, *_args("privacy.signatures", "privacy", "warning", active=False))
    await conn.execute(INSERT, *_args("sources.unsourced", "sources", "blocking"))
    # The same blocking rule, kept as it is and with a rejection added.
    await conn.execute(INSERT, *_args("integrity.hash", "integrity", "blocking", rejects=True))
    # A new version of the same rule.
    await conn.execute(
        INSERT, *_args("privacy.pii", "privacy", "blocking", version=2, parameters='{"a": 1}')
    )

    rows = await conn.fetch(
        "SELECT code, version, severity::text, is_active FROM app.publication_policy"
        " WHERE organization_id = $1 AND code <> 'quality.legibility' ORDER BY code, version",
        ORG_A,
    )
    assert [tuple(r) for r in rows] == [
        ("integrity.hash", 1, "blocking", True),
        ("privacy.pii", 1, "blocking", True),
        ("privacy.pii", 2, "blocking", True),
        ("privacy.signatures", 1, "warning", False),
        ("sources.unsourced", 1, "blocking", True),
    ]


async def test_the_guard_compares_with_the_latest_global_version(conn: asyncpg.Connection):
    """It reads the global rule, not the organisation's own earlier version."""
    await conn.execute(INSERT, *_args("sources.unsourced", "sources", "blocking"))

    # The earlier version of the organisation was stricter, the global rule is `info`: a new
    # version at `info` (the global severity) is fine, it only has to be at least that.
    await conn.execute(INSERT, *_args("sources.unsourced", "sources", "info", version=2))
    count = await conn.fetchval(
        "SELECT count(*) FROM app.publication_policy WHERE organization_id = $1"
        " AND code = 'sources.unsourced'",
        ORG_A,
    )
    assert count == 2


async def test_the_guard_does_not_touch_the_global_rules(
    conn: asyncpg.Connection, role: Literal["app_rw", "owner"]
):
    """A global row (`organization_id IS NULL`) skips the guard: only the row-level security
    stops `app_rw`, and the 14 rules stay what the migration wrote."""
    weaker = _args("integrity.hash", "integrity", "info", version=2, org=None)
    if role == "app_rw":
        await fails(conn, "row-level security", INSERT, *weaker)
    rows = await conn.fetch(
        "SELECT code, severity::text, is_active FROM app.publication_policy"
        " WHERE organization_id IS NULL"
    )
    assert len(rows) == 14
    assert {r["code"]: r["severity"] for r in rows}["integrity.hash"] == "blocking"


async def test_the_guard_also_runs_on_an_update(
    conn: asyncpg.Connection, role: Literal["app_rw", "owner"]
):
    if role == "app_rw":
        pytest.skip("`app_rw` cannot UPDATE a rule: a change is a new version")
    await conn.execute(INSERT, *_args("integrity.hash", "integrity", "blocking"))

    await fails(
        conn,
        "policy_blocking_disabled",
        "UPDATE app.publication_policy SET is_active = false"
        " WHERE organization_id = $1 AND code = 'integrity.hash'",
        ORG_A,
    )
    await fails(
        conn,
        "policy_severity_weakened",
        "UPDATE app.publication_policy SET severity = 'warning'"
        " WHERE organization_id = $1 AND code = 'integrity.hash'",
        ORG_A,
    )


async def test_an_organisation_does_not_see_the_versions_of_another(conn: asyncpg.Connection):
    await conn.execute(
        INSERT, *_args("privacy.pii", "privacy", "blocking", parameters='{"high_confidence": 0.99}')
    )

    await set_scope(conn, org=ORG_B, user=USERS[ORG_B])
    seen = await conn.fetchval(
        "SELECT count(*) FROM app.publication_policy WHERE organization_id = $1", ORG_A
    )
    assert seen == 0
    # Its own version of the same rule is independent: same code, same number, no clash.
    await conn.execute(INSERT, *_args("privacy.pii", "privacy", "blocking", org=ORG_B))
    mine = await conn.fetch(
        "SELECT organization_id, parameters::text FROM app.publication_policy"
        " WHERE code = 'privacy.pii' AND organization_id IS NOT NULL"
    )
    assert [(r[0], r[1]) for r in mine] == [(ORG_B, "{}")]

    await set_scope(conn, org=ORG_A, user=USER_A)
    mine_a = await conn.fetch(
        "SELECT parameters::text FROM app.publication_policy"
        " WHERE code = 'privacy.pii' AND organization_id IS NOT NULL"
    )
    assert [r[0] for r in mine_a] == ['{"high_confidence": 0.99}']
