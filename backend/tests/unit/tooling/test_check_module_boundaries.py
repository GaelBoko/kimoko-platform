"""Module boundary contracts (ARCHITECTURE.md §5.3): each rule rejects a forbidden import."""

from __future__ import annotations

from pathlib import Path
from types import ModuleType

import pytest

REPO_SRC = Path(__file__).resolve().parents[3] / "src" / "kimoko"


def _package(tmp_path: Path, files: dict[str, str]) -> Path:
    src = tmp_path / "kimoko"
    for rel, body in files.items():
        path = src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return src


def _rules(boundaries: ModuleType, src: Path) -> set[str]:
    return {v.rule for v in boundaries.check(src)}


def test_repository_package_is_clean(boundaries: ModuleType) -> None:
    assert boundaries.check(REPO_SRC) == []


def test_facade_import_is_allowed(boundaries: ModuleType, tmp_path: Path) -> None:
    body = (
        "from kimoko.modules.documents import api\n"
        "from kimoko.modules.documents.api import DocumentService\n"
    )
    src = _package(tmp_path, {"modules/archiving/services/archive.py": body})
    assert boundaries.check(src) == []


@pytest.mark.parametrize(
    "statement",
    [
        "from kimoko.modules.documents.services import x\n",
        "from kimoko.modules.documents import services\n",
        "import kimoko.modules.documents.repositories.page\n",
        "from kimoko.modules.documents import DocumentService\n",
    ],
)
def test_internal_import_of_another_module_is_rejected(
    boundaries: ModuleType, tmp_path: Path, statement: str
) -> None:
    src = _package(tmp_path, {"modules/archiving/services/archive.py": statement})
    assert "facade-only" in _rules(boundaries, src)


def test_dependency_outside_graph_is_rejected(boundaries: ModuleType, tmp_path: Path) -> None:
    # search -> storage passes the layers contract but is absent from the graph (§5.1).
    body = "from kimoko.modules.storage import api\n"
    src = _package(tmp_path, {"modules/search/services/s.py": body})
    assert _rules(boundaries, src) == {"allowed-graph"}


@pytest.mark.parametrize(
    "statement",
    [
        "import sqlalchemy\n",
        "from fastapi import APIRouter\n",
        "import aioboto3\n",
        "from procrastinate import App\n",
        "import httpx\n",
        "from kimoko.core.db import UnitOfWork\n",
        "from kimoko.modules.documents import api\n",
    ],
)
def test_domain_must_stay_pure(boundaries: ModuleType, tmp_path: Path, statement: str) -> None:
    src = _package(tmp_path, {"modules/archiving/domain/rules.py": statement})
    assert "domain-purity" in _rules(boundaries, src)


def test_domain_may_use_core_ids_clock_errors(boundaries: ModuleType, tmp_path: Path) -> None:
    body = (
        "from kimoko.core import ids\n"
        "from kimoko.core.clock import Clock\n"
        "from kimoko.core.errors import KimokoError\n"
        "from kimoko.modules.archiving.domain.manifest import Manifest\n"
        "from . import manifest\n"
    )
    src = _package(tmp_path, {"modules/archiving/domain/rules.py": body})
    assert boundaries.check(src) == []


def test_orm_models_stay_in_repositories(boundaries: ModuleType, tmp_path: Path) -> None:
    src = _package(
        tmp_path,
        {
            "modules/documents/repositories/page.py": (
                "from kimoko.modules.documents.models import Page\n"
            ),
            "modules/documents/services/page.py": "from ..models import Page\n",
        },
    )
    violations = boundaries.check(src)
    assert [v.rule for v in violations] == ["orm-confinement"]
    assert "services" in str(violations[0].path)


def test_public_zone_writer_is_reserved_to_publisher(
    boundaries: ModuleType, tmp_path: Path
) -> None:
    settings = "from kimoko.core.config import PublisherSettings\n"
    src = _package(
        tmp_path,
        {
            "modules/publication/publisher/writer.py": settings,
            "modules/publication/services/request.py": (
                "from kimoko.modules.publication.publisher import writer\n"
            ),
            "modules/admin/services/x.py": settings,
            "worker.py": "from kimoko.modules.publication.publisher import tasks\n",
        },
    )
    violations = boundaries.check(src)
    assert {v.rule for v in violations} == {"publisher-only"}
    assert sorted(v.path.relative_to(src).as_posix() for v in violations) == [
        "modules/admin/services/x.py",
        "modules/publication/services/request.py",
    ]


@pytest.mark.parametrize(
    ("statement", "allowed"),
    [
        ("from kimoko.core.config import PublicApiSettings\n", True),
        ("from kimoko.core import errors, ids, clock\n", True),
        ("from kimoko.public_api.routers import search\n", True),
        ("from kimoko.core.db import UnitOfWork\n", False),
        ("from kimoko.core.audit import AuditLog\n", False),
    ],
)
def test_public_api_uses_a_core_subset(
    boundaries: ModuleType, tmp_path: Path, statement: str, allowed: bool
) -> None:
    src = _package(tmp_path, {"public_api/routers/x.py": statement})
    assert (boundaries.check(src) == []) is allowed


def test_reserved_operation_only_for_archiving(boundaries: ModuleType, tmp_path: Path) -> None:
    call = "from kimoko.modules.documents import api\napi.mark_page_archived(1)\n"
    src = _package(
        tmp_path,
        {"modules/archiving/services/a.py": call, "modules/publication/services/p.py": call},
    )
    violations = boundaries.check(src)
    assert {v.rule for v in violations} == {"reserved-operation"}
    assert all("publication" in str(v.path) for v in violations)


def test_main_exit_code(boundaries: ModuleType, tmp_path: Path) -> None:
    body = "from kimoko.modules.documents import models\n"
    src = _package(tmp_path, {"modules/search/s.py": body})
    assert boundaries.main(["--src", str(src)]) == 1
    assert boundaries.main(["--src", str(REPO_SRC)]) == 0
