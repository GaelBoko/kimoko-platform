"""`app.publication_policy`, `app.publication_check_run` and `app.publication_check_result`
(DATABASE_DESIGN.md §12). The only code of `publication` that knows the three tables.

Results are written once; only the end of a run (`finished_at`, `overall_outcome`) and, in E10.4,
the lifting of an `uncertain` result are updated. `details` never carries content (DB-17)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import ids
from kimoko.modules.publication.domain.checking import EvaluatedResult, Policy
from kimoko.modules.publication.domain.checks import CheckOutcome, Severity

__all__ = ["finish_run", "insert_results", "insert_run", "read_active_policies"]

# The latest version of each global rule that is active. A rule of an organisation only sets
# parameters of a global one and never turns it off (API-12): that comes with E10.4.
_POLICIES = text(
    "SELECT DISTINCT ON (code) id, code, version, severity::text, rejects_definitively, parameters,"
    " is_active FROM app.publication_policy WHERE organization_id IS NULL"
    " ORDER BY code, version DESC"
)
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


async def read_active_policies(session: AsyncSession) -> list[Policy]:
    """The active rules, in the order of their code. A deactivated latest version is not run."""
    rows = (await session.execute(_POLICIES)).all()
    return [
        Policy(
            id=UUID(str(row[0])),
            code=str(row[1]),
            version=int(row[2]),
            severity=Severity(str(row[3])),
            rejects_definitively=bool(row[4]),
            parameters=dict(row[5]),
        )
        for row in rows
        if bool(row[6])
    ]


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
