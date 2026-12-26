"""`app.publication_policy`, `app.publication_check_run` and `app.publication_check_result`
(DATABASE_DESIGN.md §12). The only code of `publication` that knows the three tables.

Results are written once; only the end of a run (`finished_at`, `overall_outcome`) and, in E10.4,
the lifting of an `uncertain` result are updated. `details` never carries content (DB-17)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import TextClause, text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import ids
from kimoko.modules.publication.domain.checking import EvaluatedResult
from kimoko.modules.publication.domain.checks import CheckOutcome, CheckResult, Severity, is_ready

__all__ = [
    "LastRun",
    "ResultRecord",
    "checked_future_pages",
    "finish_run",
    "insert_results",
    "insert_run",
    "last_page_runs",
    "lift_result",
    "read_last_page_run",
    "read_last_run",
    "read_result",
]

_INSERT_RUN = text(
    "INSERT INTO app.publication_check_run (id, organization_id, request_id, page_id, started_at,"
    " engine_version) VALUES (:id, :org, :request, :page, :at, :engine)"
)
_INSERT_RESULT = text(
    "INSERT INTO app.publication_check_result (id, organization_id, run_id, policy_id,"
    " policy_code, policy_version, target_type, target_id, outcome, severity, details)"
    " VALUES (:id, :org, :run, :policy, :code, :version, :target_type, :target_id,"
    " CAST(:outcome AS app.check_outcome), CAST(:severity AS app.check_severity),"
    " CAST(:details AS jsonb))"
)
_FINISH = text(
    "UPDATE app.publication_check_run SET finished_at = :at,"
    " overall_outcome = CAST(:outcome AS app.check_outcome)"
    " WHERE organization_id = :org AND id = :id AND finished_at IS NULL"
)


_LAST_RUN = text(
    "SELECT id, started_at, finished_at, engine_version, overall_outcome::text"
    " FROM app.publication_check_run WHERE organization_id = :org AND request_id = :request"
    " AND page_id IS NULL ORDER BY started_at DESC, id DESC LIMIT 1"
)
_LAST_PAGE_RUN = text(
    "SELECT id, started_at, finished_at, engine_version, overall_outcome::text"
    " FROM app.publication_check_run WHERE organization_id = :org AND request_id = :request"
    " AND page_id = :page ORDER BY started_at DESC, id DESC LIMIT 1"
)
# The latest campaign of each future page of a request (E11.7c, ADR 0081).
_LAST_PAGE_RUNS = text(
    "SELECT DISTINCT ON (page_id) id, started_at, finished_at, engine_version,"
    " overall_outcome::text, page_id FROM app.publication_check_run"
    " WHERE organization_id = :org AND request_id = :request AND page_id IS NOT NULL"
    " ORDER BY page_id, started_at DESC, id DESC"
)
_FUTURE_PAGES_CHECKED = text(
    "SELECT DISTINCT page_id FROM app.publication_check_run WHERE organization_id = :org"
    " AND request_id = :request AND page_id IS NOT NULL"
)
_RESULTS = text(
    "SELECT res.id, res.policy_code, res.policy_version, res.severity::text, res.target_type,"
    " res.target_id, res.outcome::text, res.details, res.overridden_by IS NOT NULL,"
    " p.rejects_definitively FROM app.publication_check_result res"
    " JOIN app.publication_policy p ON p.id = res.policy_id"
    " WHERE res.organization_id = :org AND res.run_id = :run ORDER BY res.policy_code, res.id"
)
_RESULT = text(
    "SELECT res.id, res.policy_code, res.policy_version, res.severity::text, res.target_type,"
    " res.target_id, res.outcome::text, res.details, res.overridden_by IS NOT NULL,"
    " p.rejects_definitively, run.request_id, run.page_id FROM app.publication_check_result res"
    " JOIN app.publication_policy p ON p.id = res.policy_id"
    " JOIN app.publication_check_run run ON run.id = res.run_id"
    " AND run.organization_id = res.organization_id"
    " WHERE res.organization_id = :org AND res.id = :id"
)
_LIFT = text(
    "UPDATE app.publication_check_result SET overridden_by = :by, overridden_at = :at,"
    " override_reason = :reason WHERE organization_id = :org AND id = :id"
    " AND overridden_by IS NULL AND outcome = 'uncertain'"
)


@dataclass(frozen=True, slots=True)
class ResultRecord:
    id: UUID
    policy_code: str
    policy_version: int
    severity: Severity
    target_type: str
    target_id: UUID | None
    outcome: CheckOutcome
    details: dict[str, object]
    lifted: bool
    rejects_definitively: bool


@dataclass(frozen=True, slots=True)
class LastRun:
    id: UUID
    started_at: datetime
    finished_at: datetime | None
    engine_version: str
    overall: CheckOutcome | None
    results: tuple[ResultRecord, ...]

    def ready(self, active_blocking_codes: set[str]) -> bool:
        """A finished run whose every active blocking rule has a success (INV-11)."""
        if self.finished_at is None:
            return False
        return is_ready(
            [
                CheckResult(r.policy_code, r.outcome, r.severity, r.rejects_definitively, r.lifted)
                for r in self.results
            ],
            active_blocking_codes,
        )


async def read_last_run(
    session: AsyncSession, organization_id: UUID, request_id: UUID
) -> LastRun | None:
    """The latest campaign of the request (not the ones of a future page), with its results."""
    params = {"org": organization_id, "request": request_id}
    return await _last(session, organization_id, _LAST_RUN, params)


async def read_last_page_run(
    session: AsyncSession, organization_id: UUID, request_id: UUID, page_id: UUID
) -> LastRun | None:
    """The latest campaign of the future page `page_id` of the request (E11.7a, ADR 0079): the
    publisher adds the page only if it is ready (INV-11; E11.7b, ADR 0080)."""
    params = {"org": organization_id, "request": request_id, "page": page_id}
    return await _last(session, organization_id, _LAST_PAGE_RUN, params)


async def _last(
    session: AsyncSession,
    organization_id: UUID,
    statement: TextClause,
    params: Mapping[str, object],
) -> LastRun | None:
    row = (await session.execute(statement, params)).first()
    if row is None:
        return None
    run_id = UUID(str(row[0]))
    found = (await session.execute(_RESULTS, {"org": organization_id, "run": run_id})).all()
    return LastRun(
        id=run_id,
        started_at=row[1],
        finished_at=row[2],
        engine_version=str(row[3]),
        overall=None if row[4] is None else CheckOutcome(str(row[4])),
        results=tuple(_record(r) for r in found),
    )


def _record(r: Sequence[object]) -> ResultRecord:
    return ResultRecord(
        id=UUID(str(r[0])),
        policy_code=str(r[1]),
        policy_version=int(str(r[2])),
        severity=Severity(str(r[3])),
        target_type=str(r[4]),
        target_id=None if r[5] is None else UUID(str(r[5])),
        outcome=CheckOutcome(str(r[6])),
        details=dict(r[7]),  # type: ignore[call-overload]
        lifted=bool(r[8]),
        rejects_definitively=bool(r[9]),
    )


async def insert_run(
    session: AsyncSession,
    *,
    organization_id: UUID,
    request_id: UUID,
    page_id: UUID | None,
    at: datetime,
    engine_version: str,
) -> UUID:
    run_id = ids.new_id()
    await session.execute(
        _INSERT_RUN,
        {
            "id": run_id,
            "org": organization_id,
            "request": request_id,
            "page": page_id,
            "at": at,
            "engine": engine_version,
        },
    )
    return run_id


async def insert_results(
    session: AsyncSession,
    organization_id: UUID,
    run_id: UUID,
    results: Sequence[EvaluatedResult],
) -> None:
    for result in results:
        await session.execute(
            _INSERT_RESULT,
            {
                "id": ids.new_id(),
                "org": organization_id,
                "run": run_id,
                "policy": result.policy.id,
                "code": result.policy.code,
                "version": result.policy.version,
                "target_type": result.finding.target.type,
                "target_id": result.finding.target.id,
                "outcome": result.finding.outcome.value,
                "severity": result.policy.severity.value,
                "details": json.dumps(dict(result.finding.details), sort_keys=True),
            },
        )


async def finish_run(
    session: AsyncSession,
    organization_id: UUID,
    run_id: UUID,
    *,
    at: datetime,
    outcome: CheckOutcome,
) -> None:
    await session.execute(
        _FINISH, {"id": run_id, "org": organization_id, "at": at, "outcome": outcome.value}
    )


async def read_result(
    session: AsyncSession, organization_id: UUID, result_id: UUID
) -> tuple[UUID, UUID | None, ResultRecord] | None:
    """A result, the request it belongs to and the future page its campaign checked (None for a
    campaign of the request); None if the organisation has no such result."""
    row = (await session.execute(_RESULT, {"org": organization_id, "id": result_id})).first()
    if row is None:
        return None
    page_id = None if row[11] is None else UUID(str(row[11]))
    return UUID(str(row[10])), page_id, _record(tuple(row))


async def last_page_runs(
    session: AsyncSession, organization_id: UUID, request_id: UUID
) -> dict[UUID, LastRun]:
    """The latest campaign of each future page of the request, with its results (E11.7c)."""
    rows = (
        await session.execute(_LAST_PAGE_RUNS, {"org": organization_id, "request": request_id})
    ).all()
    found: dict[UUID, LastRun] = {}
    for row in rows:
        run_id = UUID(str(row[0]))
        results = (await session.execute(_RESULTS, {"org": organization_id, "run": run_id})).all()
        found[UUID(str(row[5]))] = LastRun(
            id=run_id,
            started_at=row[1],
            finished_at=row[2],
            engine_version=str(row[3]),
            overall=None if row[4] is None else CheckOutcome(str(row[4])),
            results=tuple(_record(r) for r in results),
        )
    return found


async def lift_result(
    session: AsyncSession,
    organization_id: UUID,
    result_id: UUID,
    *,
    by: UUID,
    at: datetime,
    reason: str,
) -> bool:
    """Lift an `uncertain` result once (E10.4a). False when it was lifted meanwhile."""
    done = await session.execute(
        _LIFT, {"org": organization_id, "id": result_id, "by": by, "at": at, "reason": reason}
    )
    return bool(getattr(done, "rowcount", 0))


async def checked_future_pages(
    session: AsyncSession, organization_id: UUID, request_id: UUID
) -> set[UUID]:
    """The future pages of the request that already have a campaign of their own (H-03)."""
    rows = await session.execute(
        _FUTURE_PAGES_CHECKED, {"org": organization_id, "request": request_id}
    )
    return {UUID(str(row[0])) for row in rows}
