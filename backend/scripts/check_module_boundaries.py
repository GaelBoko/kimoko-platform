"""Check the module boundary contracts that import-linter cannot express.

Reference: docs/ARCHITECTURE.md §4 (ARCH-01), §5.1 (allowed graph), §5.3 (contracts), §6.2.
Run by `make lint`, pre-commit and CI. Modifying it to let a change pass is forbidden
(CLAUDE.md §14): fix the code, or change the architecture by ADR first.

Rules (AST analysis of every `.py` file under the `kimoko` package):

- facade-only        an import of `kimoko.modules.<y>.<z>` from module `<x>` != `<y>`
                     needs `<z> == "api"`.
- allowed-graph      module `<x>` may only import the facade of the modules listed in §5.1.
- domain-purity      `modules/*/domain/` imports no I/O library and, from `kimoko`, only
                     `core.ids`, `core.clock`, `core.errors` and its own `domain`.
- orm-confinement    `modules/<x>/models.py` is imported only by `modules/<x>/repositories/`.
- publisher-only     `modules/publication/publisher/` and `PublisherSettings` (public-zone write
                     credentials) are imported only by the publisher and the entry points.
- public-api-subset  `kimoko.public_api` imports, from `kimoko`, only itself and
                     `core.config`, `core.errors`, `core.ids`, `core.clock`.
- reserved-operation `mark_page_archived` is referenced only by `documents` and `archiving`
                     (ARCH-01).

Usage: python backend/scripts/check_module_boundaries.py [--src PATH_TO_kimoko_PACKAGE]
"""

from __future__ import annotations

import argparse
import ast
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT_PACKAGE = "kimoko"

# ARCHITECTURE.md §5.1: "A -> B" means A may import the facade of B.
ALLOWED_GRAPH: dict[str, frozenset[str]] = {
    "ai": frozenset(),
    "identity": frozenset(),
    "storage": frozenset(),
    "provenance": frozenset(),
    "documents": frozenset({"identity", "storage", "provenance"}),
    "archiving": frozenset({"identity", "documents", "storage", "provenance"}),  # identity: E5.3
    "ingestion": frozenset({"identity", "storage", "documents"}),  # identity: ADR 0021
    "search": frozenset({"identity", "documents"}),  # identity: ADR 0055
    "publication": frozenset(
        {"identity", "archiving", "provenance", "storage", "documents", "ingestion"}
        # identity: ADR 0059 ; ingestion: ADR 0062
    ),
    "knowledge": frozenset({"archiving", "provenance", "ai"}),
    "admin": frozenset(
        {"identity", "storage", "publication", "documents", "archiving"}
        # documents, archiving: the canary organisation, ADR 0082
    ),
    "immersion": frozenset({"knowledge", "search", "ai"}),
    "laboratory": frozenset({"immersion", "provenance"}),
    "transmission": frozenset({"knowledge", "ai"}),
    "watch": frozenset({"search", "knowledge"}),
}

DOMAIN_FORBIDDEN_ROOTS = frozenset(
    {
        "sqlalchemy",
        "alembic",
        "asyncpg",
        "psycopg",
        "fastapi",
        "starlette",
        "uvicorn",
        "aioboto3",
        "boto3",
        "botocore",
        "procrastinate",
        "httpx",
        "requests",
        "aiohttp",
        "socket",
        "subprocess",
    }
)
DOMAIN_ALLOWED_CORE = frozenset({"ids", "clock", "errors"})
PUBLIC_API_ALLOWED_CORE = frozenset({"config", "errors", "ids", "clock"})
ENTRY_POINTS = frozenset({f"{ROOT_PACKAGE}.cli", f"{ROOT_PACKAGE}.worker"})
PUBLISHER_PACKAGE = f"{ROOT_PACKAGE}.modules.publication.publisher"
PUBLISHER_SETTINGS = f"{ROOT_PACKAGE}.core.config.PublisherSettings"
RESERVED_OPERATION = "mark_page_archived"
RESERVED_OPERATION_MODULES = frozenset({"documents", "archiving"})


@dataclass(frozen=True)
class Violation:
    path: Path
    line: int
    rule: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: [{self.rule}] {self.message}"


def _module_name(src: Path, file: Path) -> tuple[str, bool]:
    """Dotted module name of `file` and whether it is a package `__init__`."""
    rel = file.relative_to(src.parent).with_suffix("")
    parts = list(rel.parts)
    is_package = parts[-1] == "__init__"
    if is_package:
        parts = parts[:-1]
    return ".".join(parts), is_package


def _resolve_relative(importer: str, is_package: bool, level: int, module: str | None) -> str:
    base = importer.split(".")
    if not is_package:
        base = base[:-1]
    if level > 1:
        base = base[: len(base) - (level - 1)]
    return ".".join([*base, module] if module else base)


def _imports(tree: ast.AST, importer: str, is_package: bool) -> Iterator[tuple[int, str]]:
    """Yield (line, dotted target) for every import; `from a import b` yields `a.b`."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                module = _resolve_relative(importer, is_package, node.level, node.module)
            else:
                module = node.module or ""
            for alias in node.names:
                yield node.lineno, module if alias.name == "*" else f"{module}.{alias.name}"


def _module_of(dotted: str) -> str | None:
    parts = dotted.split(".")
    if len(parts) >= 3 and parts[0] == ROOT_PACKAGE and parts[1] == "modules":
        return parts[2]
    return None


def _within(dotted: str, package: str) -> bool:
    return dotted == package or dotted.startswith(package + ".")


def check_file(src: Path, file: Path) -> list[Violation]:
    importer, is_package = _module_name(src, file)
    tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
    violations: list[Violation] = []

    def report(line: int, rule: str, message: str) -> None:
        violations.append(Violation(file, line, rule, message))

    own = _module_of(importer)
    in_domain = own is not None and _within(importer, f"{ROOT_PACKAGE}.modules.{own}.domain")
    in_public_api = _within(importer, f"{ROOT_PACKAGE}.public_api")

    for line, target in _imports(tree, importer, is_package):
        parts = target.split(".")
        root = parts[0]
        target_module = _module_of(target)

        if own is not None and target_module is not None and target_module != own:
            if len(parts) < 4 or parts[3] != "api":
                report(
                    line,
                    "facade-only",
                    f"{target} : passer par {ROOT_PACKAGE}.modules.{target_module}.api",
                )
            if target_module not in ALLOWED_GRAPH.get(own, frozenset()):
                report(
                    line,
                    "allowed-graph",
                    f"{own} -> {target_module} absent du graphe (ARCHITECTURE.md §5.1)",
                )

        if in_domain:
            if root in DOMAIN_FORBIDDEN_ROOTS:
                report(line, "domain-purity", f"domain/ n'importe pas {root}")
            elif root == ROOT_PACKAGE:
                core_ok = len(parts) >= 3 and parts[1] == "core" and parts[2] in DOMAIN_ALLOWED_CORE
                own_domain = _within(target, f"{ROOT_PACKAGE}.modules.{own}.domain")
                if not (core_ok or own_domain):
                    report(line, "domain-purity", f"domain/ n'importe pas {target}")

        if target_module is not None and len(parts) >= 4 and parts[3] == "models":
            repositories = f"{ROOT_PACKAGE}.modules.{target_module}.repositories"
            if not _within(importer, repositories):
                report(line, "orm-confinement", f"{target} importé hors de {repositories}")

        publisher_target = _within(target, PUBLISHER_PACKAGE) or target == PUBLISHER_SETTINGS
        if publisher_target and not (
            _within(importer, PUBLISHER_PACKAGE) or importer in ENTRY_POINTS
        ):
            report(line, "publisher-only", f"{target} réservé au publisher (ADR 0003)")

        if in_public_api and root == ROOT_PACKAGE:
            core_ok = len(parts) >= 3 and parts[1] == "core" and parts[2] in PUBLIC_API_ALLOWED_CORE
            if not (core_ok or _within(target, f"{ROOT_PACKAGE}.public_api")):
                report(line, "public-api-subset", f"public_api n'importe pas {target}")

    if own not in RESERVED_OPERATION_MODULES:
        for node in ast.walk(tree):
            name = None
            if isinstance(node, ast.Attribute):
                name = node.attr
            elif isinstance(node, ast.Name):
                name = node.id
            elif isinstance(node, ast.alias):
                name = node.name.rsplit(".", 1)[-1]
            if name == RESERVED_OPERATION:
                line = getattr(node, "lineno", 1)
                report(
                    line,
                    "reserved-operation",
                    f"{RESERVED_OPERATION} réservé à archiving (ARCH-01)",
                )
    return violations


def check(src: Path) -> list[Violation]:
    """Check every Python file of the `kimoko` package rooted at `src`."""
    violations: list[Violation] = []
    for file in sorted(src.rglob("*.py")):
        violations.extend(check_file(src, file))
    return violations


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Module boundary contracts (ARCHITECTURE.md §5.3)")
    default_src = Path(__file__).resolve().parents[1] / "src" / ROOT_PACKAGE
    parser.add_argument("--src", type=Path, default=default_src)
    args = parser.parse_args(argv)
    violations = check(args.src.resolve())
    if violations:
        print("Frontières de modules non respectées (ARCHITECTURE.md §5.3) :")
        for violation in violations:
            print(f"  {violation}")
        return 1
    print("check_module_boundaries: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
