"""The permission matrix in code is the table of SECURITY_MODEL.md §5.3, cell by cell."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kimoko.core.security.permissions import (
    MATRIX_ROLES,
    PERMISSION_MATRIX,
    ROLE_SCOPES,
    Grant,
    Permission,
    RoleScope,
)

SECURITY_MODEL = Path(__file__).resolve().parents[4] / "docs" / "SECURITY_MODEL.md"
_ROW = re.compile(r"^\| `(?P<perm>[a-z_.]+)`[^|]*\|(?P<cells>.*)\|\s*$")


def _documented_matrix() -> tuple[list[str], dict[str, list[str]]]:
    text = SECURITY_MODEL.read_text(encoding="utf-8")
    section = text.split("### 5.3 Matrice des permissions (phase 1)", 1)[1].split("\nNotes", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("|")]
    header = [cell.strip() for cell in lines[0].strip("|").split("|")][1:]
    rows: dict[str, list[str]] = {}
    for line in lines[2:]:
        match = _ROW.match(line)
        assert match, f"Unreadable matrix row: {line}"
        rows[match["perm"]] = [cell.strip() for cell in match["cells"].split("|")]
    return header, rows


def _grant(cell: str) -> Grant | None:
    """Reading of a cell, following the qualifiers of SECURITY_MODEL.md §5.2."""
    if cell == "—":
        return None
    if cell.startswith("own + archivé de l'org"):
        return Grant.OWN_OR_ORG_ARCHIVED
    if cell.startswith("own"):
        return Grant.OWN
    if cell == "inv":
        return Grant.INVITED
    if cell.startswith("inst"):
        return Grant.INSTITUTIONAL
    if cell == "agg":
        return Grant.AGGREGATE
    if cell == "approbateurs de la demande":
        return Grant.REQUEST_APPROVER
    if cell.startswith("technique") or "`platform`" in cell:
        return Grant.PLATFORM_CHAIN
    if cell.startswith(("✔", "paramètres org")):
        return Grant.ALL
    raise AssertionError(f"Unknown matrix cell: {cell!r}")


def test_columns_are_the_phase_1_roles():
    header, _ = _documented_matrix()
    assert tuple(header) == MATRIX_ROLES


def test_every_documented_permission_is_in_code_and_back():
    _, rows = _documented_matrix()
    assert set(rows) == {permission.value for permission in Permission}
    # The ROADMAP announced 34 permissions; §5.3 lists 33 and prevails (CLAUDE.md §2.2).
    assert len(rows) == len(Permission) == 33


def test_every_cell_matches_the_security_model():
    header, rows = _documented_matrix()
    for permission, cells in rows.items():
        expected = {
            role: grant for role, cell in zip(header, cells, strict=True) if (grant := _grant(cell))
        }
        assert dict(PERMISSION_MATRIX[Permission(permission)]) == expected, permission


@pytest.mark.parametrize("permission", list(Permission))
def test_platform_roles_never_read_private_content(permission: Permission):
    """INV-5: supervision and operation see no private content, even read-only (§5.3 notes)."""
    content_reads = {
        Permission.DOCUMENT_READ,
        Permission.FILE_ORIGINAL_READ,
        Permission.SEARCH_PRIVATE,
        Permission.PAGE_QUARANTINE_READ,
        Permission.DOCUMENT_EXPORT,
    }
    for role in ("central_supervisor", "platform_operator"):
        if permission in content_reads:
            assert role not in PERMISSION_MATRIX[permission]


def test_guest_contributor_only_acts_on_invited_documents():
    """H-08: never `page.archive`, `document.seal` or `publication.*`; only `inv` grants."""
    for permission, cells in PERMISSION_MATRIX.items():
        grant = cells.get("guest_contributor")
        if permission is Permission.PUBLIC_READ:
            assert grant is Grant.ALL
        else:
            assert grant in (None, Grant.INVITED), permission
    assert ROLE_SCOPES["guest_contributor"] is RoleScope.DOCUMENT
