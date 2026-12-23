"""`app.publication_policy` (DATABASE_DESIGN.md §12): the global rules and the versions an
organisation sets on them (E10.4b; API-12). The only code of `publication` that knows the table.

A rule is a row; a change is a new row (`app_rw` cannot `UPDATE`). The rule that runs is the latest
global version merged with the latest version of the organisation, never weaker than the global
one (`domain.policy_settings.effective`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import ids
from kimoko.modules.publication.domain.checking import Policy
from kimoko.modules.publication.domain.checks import Severity
from kimoko.modules.publication.domain.policy_settings import RuleRow, effective

__all__ = [
    "PolicyRecord",
    "insert_version",
    "read_active_policies",
    "read_policies",
]

_COLUMNS = (
    "id, code, version, name_fr, family, severity::text, rejects_definitively, is_active,"
    " parameters, created_at"
)
# Latest version of each rule: the global ones, and those of the organisation.
_LATEST = text(
    f"SELECT DISTINCT ON (organization_id IS NULL, code) {_COLUMNS},"  # noqa: S608
    " organization_id IS NULL FROM app.publication_policy"
    " WHERE organization_id IS NULL OR organization_id = :org"
    " ORDER BY organization_id IS NULL, code, version DESC"
)
_INSERT = text(
    "INSERT INTO app.publication_policy (id, code, version, organization_id, name_fr, family,"
    " severity, rejects_definitively, is_active, parameters, created_at) VALUES (:id, :code,"
    " :version, :org, :name, :family, CAST(:severity AS app.check_severity), :rejects, :active,"
    " CAST(:parameters AS jsonb), :at)"
)


@dataclass(frozen=True, slots=True)
class PolicyRecord:
    """A rule as it runs for the organisation, and where it comes from."""

    id: UUID  # of the row that runs: the organisation's version, else the global one
    code: str
    version: int
    name_fr: str
    family: str
    rule: RuleRow
    source: str  # `global` or `organization`
    global_version: int
    global_rule: RuleRow
    created_at: datetime


def _row(row: tuple[object, ...]) -> RuleRow:
    return RuleRow(
        severity=Severity(str(row[5])),
        rejects_definitively=bool(row[6]),
        is_active=bool(row[7]),
        parameters=dict(row[8]),  # type: ignore[call-overload]
    )


async def read_policies(session: AsyncSession, organization_id: UUID) -> list[PolicyRecord]:
    """Every global rule, merged with the organisation's latest version of it, by code."""
    rows = (await session.execute(_LATEST, {"org": organization_id})).all()
    organization = {str(r[1]): tuple(r) for r in rows if not r[10]}
    records = []
    for raw in (tuple(r) for r in rows if r[10]):
        code = str(raw[1])
        mine = organization.get(code)
        glob = _row(raw)
        merged = effective(glob, None if mine is None else _row(mine))
        origin = mine or raw
        records.append(
            PolicyRecord(
                id=UUID(str(origin[0])),
                code=code,
                version=int(str(origin[2])),
                name_fr=str(raw[3]),
                family=str(raw[4]),
                rule=merged,
                source="global" if mine is None else "organization",
                global_version=int(str(raw[2])),
                global_rule=glob,
                created_at=origin[9],
            )
        )
    return sorted(records, key=lambda r: r.code)


async def read_active_policies(session: AsyncSession, organization_id: UUID) -> list[Policy]:
    """The rules that run for the organisation: active, in the order of their code."""
    return [
        Policy(
            id=r.id,
            code=r.code,
            version=r.version,
            severity=r.rule.severity,
            rejects_definitively=r.rule.rejects_definitively,
            parameters=r.rule.parameters,
        )
        for r in await read_policies(session, organization_id)
        if r.rule.is_active
    ]


async def insert_version(
    session: AsyncSession,
    organization_id: UUID,
    record: PolicyRecord,
    *,
    rule: RuleRow,
    at: datetime,
) -> tuple[UUID, int]:
    """The next version of the organisation's rule (1 the first time). The unique index refuses
    two versions written at once (`VERSION_CONFLICT`); the guard trigger refuses a weaker rule."""
    version = record.version + 1 if record.source == "organization" else 1
    row_id = ids.new_id()
    await session.execute(
        _INSERT,
        {
            "id": row_id,
            "code": record.code,
            "version": version,
            "org": organization_id,
            "name": record.name_fr,
            "family": record.family,
            "severity": rule.severity.value,
            "rejects": rule.rejects_definitively,
            "active": rule.is_active,
            "parameters": json.dumps(dict(rule.parameters), sort_keys=True),
            "at": at,
        },
    )
    return row_id, version
