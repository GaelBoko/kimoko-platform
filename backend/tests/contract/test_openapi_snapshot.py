"""The versioned contracts match the applications (CLAUDE.md §9.5, DEPLOYMENT.md §14.1).

A change of API without `make openapi` fails here, in `make test` and in CI.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kimoko.cli import CONTRACT_FILES, openapi_documents

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"


@pytest.mark.parametrize("name", sorted(CONTRACT_FILES.values()))
def test_contract_snapshot_is_up_to_date(name: str) -> None:
    committed = (CONTRACTS / name).read_text(encoding="utf-8")
    assert committed == openapi_documents()[name], f"contracts/{name} is stale: run `make openapi`"


def test_public_contract_exposes_only_public_paths() -> None:
    # INV-3 / ADR 0003: the public service serves /public/v1 only.
    public = json.loads(openapi_documents()[CONTRACT_FILES["public"]])
    assert public["paths"]
    assert all(path.startswith("/public/v1/") for path in public["paths"])


def test_private_contract_exposes_only_private_paths() -> None:
    private = json.loads(openapi_documents()[CONTRACT_FILES["private"]])
    assert private["paths"]
    assert all(path.startswith("/api/v1/") for path in private["paths"])
