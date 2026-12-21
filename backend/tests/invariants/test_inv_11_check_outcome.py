"""INV-11 — only `passed` is a success: `uncertain`, `error` and `skipped` never are (CLAUDE.md §3).

The rule is written twice: in the domain (`is_ready`, `is_rejected`) and in the view
`v_publication_run_ready` (E10.1, DATABASE_DESIGN.md §15.1). Both run on the same cases, with
`app_rw` and with the owner: a campaign is ready exactly when each blocking result is `passed`, or
`uncertain` and lifted by a person; a lifted `failed` does not exist (the database refuses it).
"""

from __future__ import annotations

import itertools
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.ids import new_id
from kimoko.modules.publication.api import (
    CheckOutcome,
    CheckResult,
    Severity,
    is_ready,
    is_rejected,
)
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import row_id
from tests.invariants._archived import ORG_A, USER_A, connection, fails

pytestmark = pytest.mark.docker

REQUEST_A = row_id("publication_request", ORG_A)
OUTCOMES = list(CheckOutcome)


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, request.param):
        yield opened


@dataclass(frozen=True, slots=True)
class Case:
    code: str
    outcome: CheckOutcome
    lifted: bool = False


async def _run(conn: asyncpg.Connection, cases: list[Case]) -> tuple[UUID, list[CheckResult]]:
    """A campaign with one result per case; the severity is that of the global rule."""
    run = new_id()
    await conn.execute(
        "INSERT INTO app.publication_check_run (id, organization_id, request_id, engine_version)"
        " VALUES ($1, $2, $3, '1.0.0')",
        run, ORG_A, REQUEST_A,
    )  # fmt: skip
    results = []
    for case in cases:
        rule = await conn.fetchrow(
            "SELECT id, version, severity::text AS severity, rejects_definitively"
            " FROM app.publication_policy WHERE code = $1 AND organization_id IS NULL",
            case.code,
        )
        result = new_id()
        await conn.execute(
            "INSERT INTO app.publication_check_result (id, organization_id, run_id, policy_id,"
            " policy_code, policy_version, target_type, outcome, severity)"
            " VALUES ($1, $2, $3, $4, $5, $6, 'request', $7::app.check_outcome,"
            " $8::app.check_severity)",
            result, ORG_A, run, rule["id"], case.code, rule["version"], case.outcome.value,
            rule["severity"],
        )  # fmt: skip
        if case.lifted:
            await conn.execute(
                "UPDATE app.publication_check_result SET overridden_by = $2,"
                " overridden_at = now(), override_reason = 'Vérifié' WHERE id = $1",
                result, USER_A,
            )  # fmt: skip
        results.append(
            CheckResult(
                case.code,
                case.outcome,
                Severity(rule["severity"]),
                rule["rejects_definitively"],
                case.lifted,
            )
        )
    return run, results


async def _view(conn: asyncpg.Connection, run: UUID) -> tuple[bool, bool]:
    row = await conn.fetchrow(
        "SELECT ready, rejected FROM app.v_publication_run_ready WHERE run_id = $1", run
    )
    return bool(row["ready"]), bool(row["rejected"])  # NULL (no blocking result) is not ready


@pytest.mark.parametrize(("first", "second"), list(itertools.product(OUTCOMES, OUTCOMES)))
async def test_the_view_and_the_domain_agree_on_two_blocking_results(
    conn: asyncpg.Connection, first: CheckOutcome, second: CheckOutcome
):
    for lifted in (False, True):
        if lifted and CheckOutcome.UNCERTAIN not in (first, second):
            continue
        cases = [
            Case("integrity.archived", first, lifted and first is CheckOutcome.UNCERTAIN),
            Case("integrity.hash", second, lifted and second is CheckOutcome.UNCERTAIN),
        ]
        run, results = await _run(conn, cases)

        ready, _ = await _view(conn, run)

        assert ready == is_ready(results, {"integrity.archived", "integrity.hash"})
        if first is second is CheckOutcome.PASSED:
            assert ready
        elif not lifted:
            assert not ready, (first, second)  # anything but `passed` stops the campaign


@pytest.mark.parametrize("outcome", OUTCOMES)
async def test_a_warning_never_stops_a_campaign(conn: asyncpg.Connection, outcome: CheckOutcome):
    cases = [Case("integrity.archived", CheckOutcome.PASSED), Case("quality.legibility", outcome)]
    run, results = await _run(conn, cases)

    assert (await _view(conn, run))[0] is True
    assert is_ready(results, {"integrity.archived"})


@pytest.mark.parametrize("outcome", OUTCOMES)
async def test_a_definitive_rejection_is_any_non_passed_result_of_such_a_rule(
    conn: asyncpg.Connection, outcome: CheckOutcome
):
    run, results = await _run(conn, [Case("consent.sacred", outcome)])

    _, rejected = await _view(conn, run)

    assert rejected == is_rejected(results) == (outcome is not CheckOutcome.PASSED)


async def test_a_lifted_uncertain_result_lets_the_campaign_through_a_lifted_failed_cannot_exist(
    conn: asyncpg.Connection,
):
    run, results = await _run(conn, [Case("integrity.archived", CheckOutcome.UNCERTAIN, True)])
    assert (await _view(conn, run))[0] is True
    assert is_ready(results, {"integrity.archived"})

    failed, _ = await _run(conn, [Case("integrity.hash", CheckOutcome.FAILED)])
    await fails(
        conn,
        "ck_check_override_only_uncertain",
        "UPDATE app.publication_check_result SET overridden_by = $2, overridden_at = now(),"
        " override_reason = 'Forcer' WHERE run_id = $1",
        failed, USER_A,
    )  # fmt: skip


async def test_a_campaign_without_result_is_not_ready_and_a_missing_rule_is_the_services_to_see(
    conn: asyncpg.Connection,
):
    empty, _ = await _run(conn, [])
    assert (
        await conn.fetchval(
            "SELECT count(*) FROM app.v_publication_run_ready WHERE run_id = $1", empty
        )
        == 0
    )  # no row, so not ready

    # The view only sees the results that exist: a campaign that forgot an active blocking rule
    # looks ready to it. `is_ready` knows the active rules and refuses (DATABASE_DESIGN §15.1).
    run, results = await _run(conn, [Case("integrity.archived", CheckOutcome.PASSED)])
    assert (await _view(conn, run))[0] is True
    assert not is_ready(results, {"integrity.archived", "integrity.hash"})
